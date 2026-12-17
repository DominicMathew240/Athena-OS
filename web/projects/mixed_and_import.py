"""P1 Mixed-input case pairing (Master Task F04) and labelled dataset reuse/import (Master Task F05)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone as dt_timezone
from typing import Any

from django.db import transaction

from . import combined_decision, multimodal_runtime, permissions
from .models import Asset, BoxAnnotation, Project
from .training.lifecycle import LifecycleError


# -- F04: Mixed Inputs (Photo + Spreadsheet Row Paired by Explicit Case ID) ------------------


def _parse_iso(ts: Any) -> datetime | None:
    if not ts:
        return None
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=dt_timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_timezone.utc)
    except ValueError:
        return None


def evaluate_mixed_input_case(
    *,
    case_id: str,
    photo_step: dict[str, Any] | None,
    spreadsheet_rows: list[dict[str, Any]],
    pairing_confirmed: bool = True,
    max_row_age_seconds: int = 3600,
    now: datetime | None = None,
) -> dict[str, Any]:
    """F04: Pair a photo tool result with a spreadsheet row strictly by explicit case_id.

    NEVER joins by row order. Rejects wrong IDs, missing inputs, duplicates, stale rows,
    and unconfirmed pairings into Needs review while preserving the Section 5 decision rule.
    """
    cid = str(case_id or "").strip()
    if not cid:
        return {
            **combined_decision.combine_outcomes(None, None, input_usable=False, view_confirmed=False),
            "case_id": "",
            "pairing_status": "missing_case_id",
            "reason_codes": ["missing_case_id"],
            "summary_text": "An explicit case_id is required to pair a photo with a spreadsheet row. Never join by row order.",
        }

    now_dt = now or datetime.now(dt_timezone.utc)
    problems: list[str] = []

    # 1. Validate photo step
    if not photo_step:
        p_ev = combined_decision.StepEvaluation(
            slot_key="photo",
            title="Photo check",
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
            status="failed",
            outcome=combined_decision.OUTCOME_UNKNOWN,
            reason_code="missing_photo_input",
            reason_text="No photo result was provided for this case.",
            matched_labels=(),
            detection_count=0,
        )
        problems.append("missing_photo_input")
    elif str(photo_step.get("case_id") or "").strip() != cid:
        p_ev = combined_decision.StepEvaluation(
            slot_key="photo",
            title=str(photo_step.get("title") or "Photo check"),
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
            status="stale",
            outcome=combined_decision.OUTCOME_UNKNOWN,
            reason_code="photo_case_id_mismatch",
            reason_text=f"Photo case_id ({photo_step.get('case_id')!r}) does not match {cid!r}.",
            matched_labels=(),
            detection_count=0,
        )
        problems.append("photo_case_id_mismatch")
    else:
        p_ev = combined_decision.StepEvaluation(
            slot_key="photo",
            title=str(photo_step.get("title") or "Photo check"),
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
            status=str(photo_step.get("status") or "succeeded"),
            outcome=str(photo_step.get("outcome") or combined_decision.OUTCOME_UNKNOWN),
            reason_code=str(photo_step.get("reason_code") or "photo_checked"),
            reason_text=str(photo_step.get("reason_text") or "Photo checked."),
            matched_labels=tuple(photo_step.get("matched_labels") or ()),
            detection_count=int(photo_step.get("detection_count") or 0),
        )

    # 2. Match spreadsheet row strictly by case_id (never by index!)
    matches = [r for r in (spreadsheet_rows or []) if str(r.get("case_id") or "").strip() == cid]
    matched_row: dict[str, Any] | None = None
    if len(matches) == 0:
        t_ev = combined_decision.StepEvaluation(
            slot_key="spreadsheet",
            title="Spreadsheet check",
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
            status="failed",
            outcome=combined_decision.OUTCOME_UNKNOWN,
            reason_code="missing_spreadsheet_row",
            reason_text=f"No spreadsheet row matched case_id {cid!r}.",
            matched_labels=(),
            detection_count=0,
        )
        problems.append("missing_spreadsheet_row")
    elif len(matches) > 1:
        t_ev = combined_decision.StepEvaluation(
            slot_key="spreadsheet",
            title="Spreadsheet check",
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
            status="failed",
            outcome=combined_decision.OUTCOME_UNKNOWN,
            reason_code="duplicate_case_id",
            reason_text=f"Found {len(matches)} spreadsheet rows with case_id {cid!r}; unique match required.",
            matched_labels=(),
            detection_count=0,
        )
        problems.append("duplicate_case_id")
    else:
        matched_row = matches[0]
        row_ts = _parse_iso(matched_row.get("updated_at") or matched_row.get("capture_time"))
        is_stale = bool(row_ts and (now_dt - row_ts).total_seconds() > max_row_age_seconds)
        if is_stale:
            t_ev = combined_decision.StepEvaluation(
                slot_key="spreadsheet",
                title=str(matched_row.get("title") or "Spreadsheet check"),
                check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
                status="stale",
                outcome=combined_decision.OUTCOME_UNKNOWN,
                reason_code="stale_spreadsheet_row",
                reason_text="Matched spreadsheet row is older than the allowed freshness window.",
                matched_labels=(),
                detection_count=0,
            )
            problems.append("stale_spreadsheet_row")
        elif not pairing_confirmed:
            t_ev = combined_decision.StepEvaluation(
                slot_key="spreadsheet",
                title=str(matched_row.get("title") or "Spreadsheet check"),
                check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
                status="stale",
                outcome=combined_decision.OUTCOME_UNKNOWN,
                reason_code="pairing_unconfirmed",
                reason_text="A person has not confirmed that this photo and spreadsheet row belong to the same package.",
                matched_labels=(),
                detection_count=0,
            )
            problems.append("pairing_unconfirmed")
        else:
            t_ev = combined_decision.StepEvaluation(
                slot_key="spreadsheet",
                title=str(matched_row.get("title") or "Spreadsheet check"),
                check_kind=combined_decision.CHECK_PRESENCE_CONCERN,
                status=str(matched_row.get("status") or "succeeded"),
                outcome=str(matched_row.get("outcome") or combined_decision.OUTCOME_UNKNOWN),
                reason_code=str(matched_row.get("reason_code") or "tabular_checked"),
                reason_text=str(matched_row.get("reason_text") or "Spreadsheet check completed."),
                matched_labels=tuple(matched_row.get("matched_labels") or ()),
                detection_count=int(matched_row.get("detection_count") or 0),
            )

    decision = combined_decision.combine_outcomes(p_ev, t_ev, input_usable=True, view_confirmed=True)
    return {
        **decision,
        "case_id": cid,
        "pairing_confirmed": bool(pairing_confirmed),
        "pairing_status": "paired" if not problems else problems[0],
        "matched_source": matched_row.get("source") if matched_row else None,
        "problems": problems,
    }


# -- F05: Dataset Reuse ("Use my labelled data" — COCO, YOLO, Mapped CSV) --------------------


def preview_labelled_import(
    project: Project,
    *,
    fmt: str,
    payload: Any,
    class_names: list[str] | None = None,
) -> dict[str, Any]:
    """F05: Preview COCO JSON, YOLO box lines, or mapped CSV before commit.

    Reports additions, conflicts, duplicates, rejected entries, and explicit format-loss warnings.
    """
    fmt_norm = str(fmt or "").strip().lower()
    if fmt_norm not in ("coco", "yolo", "mapped_csv"):
        raise LifecycleError("Supported import formats are 'coco', 'yolo', and 'mapped_csv'.", 400)

    if fmt_norm == "mapped_csv":
        raw = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload or b"")
        prev = multimodal_runtime.preview_text_csv_mapping(raw)
        return {
            "format": "mapped_csv",
            "additions": prev["valid_count"],
            "conflicts": [],
            "duplicates": [],
            "rejected": prev["bad_rows"],
            "format_loss_warnings": [
                "CSV mapping keeps text and label columns; extra metadata columns are preserved only in the archived raw file."
            ],
            "details": prev,
        }

    existing_assets = {a.filename: a for a in project.assets.all()}
    known_labels = set(project.labels or [])
    additions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    format_loss_warnings: list[str] = []

    if fmt_norm == "coco":
        data = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
        if not isinstance(data, dict) or not isinstance(data.get("images"), list) or not isinstance(data.get("annotations"), list):
            raise LifecycleError("COCO JSON must be an object containing 'images', 'categories', and 'annotations' lists.", 400)
        cat_map = {c["id"]: str(c["name"]) for c in (data.get("categories") or []) if isinstance(c, dict) and "id" in c and "name" in c}
        img_map = {img["id"]: img for img in data["images"] if isinstance(img, dict) and "id" in img}
        if any(a.get("segmentation") or a.get("keypoints") for a in data["annotations"] if isinstance(a, dict)):
            format_loss_warnings.append(
                "COCO segmentation masks and keypoints are ignored; only bounding boxes are imported into box-detection projects."
            )
        format_loss_warnings.append("COCO format does not carry reviewer audit history; imported boxes enter with provenance='import:coco'.")

        seen_keys: set[tuple] = set()
        for idx, ann in enumerate(data["annotations"]):
            if not isinstance(ann, dict):
                rejected.append({"index": idx, "reason": "Annotation entry is not an object."})
                continue
            img = img_map.get(ann.get("image_id"))
            if img is None:
                rejected.append({"index": idx, "reason": f"Unknown image_id {ann.get('image_id')!r}."})
                continue
            label = cat_map.get(ann.get("category_id"))
            if not label:
                rejected.append({"index": idx, "reason": f"Unknown category_id {ann.get('category_id')!r}."})
                continue
            bbox = ann.get("bbox")
            w_img = float(img.get("width") or 0)
            h_img = float(img.get("height") or 0)
            if not isinstance(bbox, list) or len(bbox) != 4 or w_img <= 0 or h_img <= 0:
                rejected.append({"index": idx, "reason": "Invalid bbox or image dimensions."})
                continue
            bx, by, bw, bh = [float(v) for v in bbox]
            nx, ny, nw, nh = bx / w_img, by / h_img, bw / w_img, bh / h_img
            if nw <= 0 or nh <= 0 or nx < 0 or ny < 0 or nx + nw > 1.001 or ny + nh > 1.001:
                rejected.append({"index": idx, "reason": "Box falls outside image bounds or has zero area."})
                continue
            fname = str(img.get("file_name") or "")
            if known_labels and label not in known_labels:
                conflicts.append({"index": idx, "filename": fname, "label": label, "reason": f"Label {label!r} is not in project labels."})
            dedup_key = (fname, label, round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4))
            if dedup_key in seen_keys:
                duplicates.append({"index": idx, "filename": fname, "label": label})
                continue
            seen_keys.add(dedup_key)
            additions.append(
                {
                    "filename": fname,
                    "asset_matched": fname in existing_assets,
                    "label": label,
                    "box": {"x": round(nx, 6), "y": round(ny, 6), "width": round(min(nw, 1.0 - nx), 6), "height": round(min(nh, 1.0 - ny), 6)},
                }
            )
    else:  # yolo: dict[filename -> text lines of "class_id cx cy w h"]
        if not isinstance(payload, dict):
            raise LifecycleError("YOLO import expects a JSON object mapping image filename -> YOLO label text.", 400)
        names = list(class_names or project.labels or [])
        format_loss_warnings.append(
            "YOLO text format does not store image pixel dimensions, source groups, or review timestamps."
        )
        seen_keys = set()
        for fname, text in payload.items():
            for line_no, raw_line in enumerate(str(text or "").splitlines(), start=1):
                parts = raw_line.strip().split()
                if not parts:
                    continue
                if len(parts) != 5:
                    rejected.append({"filename": fname, "line": line_no, "reason": "YOLO line must have 5 values: class cx cy w h."})
                    continue
                try:
                    cid = int(parts[0])
                    cx, cy, bw, bh = [float(x) for x in parts[1:]]
                except ValueError:
                    rejected.append({"filename": fname, "line": line_no, "reason": "Non-numeric YOLO coordinates."})
                    continue
                if cid < 0 or cid >= len(names):
                    rejected.append({"filename": fname, "line": line_no, "reason": f"Class index {cid} out of range."})
                    continue
                x = cx - bw / 2.0
                y = cy - bh / 2.0
                if bw <= 0 or bh <= 0 or x < -0.001 or y < -0.001 or x + bw > 1.001 or y + bh > 1.001:
                    rejected.append({"filename": fname, "line": line_no, "reason": "YOLO box falls outside [0, 1]."})
                    continue
                label = names[cid]
                x, y = max(0.0, x), max(0.0, y)
                dedup_key = (fname, label, round(x, 4), round(y, 4), round(bw, 4), round(bh, 4))
                if dedup_key in seen_keys:
                    duplicates.append({"filename": fname, "line": line_no, "label": label})
                    continue
                seen_keys.add(dedup_key)
                additions.append(
                    {
                        "filename": fname,
                        "asset_matched": fname in existing_assets,
                        "label": label,
                        "box": {"x": round(x, 6), "y": round(y, 6), "width": round(min(bw, 1.0 - x), 6), "height": round(min(bh, 1.0 - y), 6)},
                    }
                )

    return {
        "format": fmt_norm,
        "additions_count": len(additions),
        "additions": additions,
        "conflicts": conflicts,
        "duplicates": duplicates,
        "rejected": rejected,
        "format_loss_warnings": format_loss_warnings,
    }


def commit_labelled_import(
    project: Project,
    user,
    *,
    fmt: str,
    payload: Any,
    class_names: list[str] | None = None,
) -> dict[str, Any]:
    """F05: Commit previewed COCO/YOLO box annotations onto matching project assets with rollback batch ID."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    preview = preview_labelled_import(project, fmt=fmt, payload=payload, class_names=class_names)
    if preview["format"] == "mapped_csv":
        raw = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload or b"")
        return multimodal_runtime.import_mapped_text_csv(project, user, raw)

    batch_id = f"import-{uuid.uuid4().hex[:12]}"
    assets_by_name = {a.filename: a for a in project.assets.all()}
    created_ids: list[str] = []
    skipped_unmatched = 0

    with transaction.atomic():
        new_labels = set(project.labels or [])
        for item in preview["additions"]:
            asset = assets_by_name.get(item["filename"])
            if asset is None:
                skipped_unmatched += 1
                continue
            b = item["box"]
            box = BoxAnnotation.objects.create(
                asset=asset,
                label=item["label"],
                x=b["x"],
                y=b["y"],
                width=b["width"],
                height=b["height"],
                origin=BoxAnnotation.ORIGIN_MANUAL,
                status=BoxAnnotation.STATUS_ACCEPTED,
                model_name=batch_id,
                created_by=user if getattr(user, "is_authenticated", False) else None,
            )
            new_labels.add(item["label"])
            created_ids.append(str(box.id))
        if sorted(new_labels) != sorted(project.labels or []):
            project.labels = sorted(new_labels)
            project.save(update_fields=("labels",))

    return {
        "import_batch_id": batch_id,
        "format": preview["format"],
        "boxes_created": len(created_ids),
        "skipped_unmatched_images": skipped_unmatched,
        "duplicates_skipped": len(preview["duplicates"]),
        "rejected_count": len(preview["rejected"]),
        "format_loss_warnings": preview["format_loss_warnings"],
    }


def rollback_labelled_import(project: Project, user, *, import_batch_id: str) -> dict[str, Any]:
    """F05: Roll back one committed labelled import batch by its import_batch_id."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    if not import_batch_id or not str(import_batch_id).startswith("import-"):
        raise LifecycleError("Invalid import_batch_id.", 400)
    deleted, _ = BoxAnnotation.objects.filter(asset__project=project, model_name=import_batch_id).delete()
    return {"import_batch_id": import_batch_id, "boxes_removed": deleted}


def task_sample_and_broken_fixtures(recipe_key: str) -> dict[str, Any]:
    """F05: One clearly marked valid sample fixture and one broken fixture per supported task."""
    fixtures = {
        "vision-detection": {
            "sample": {
                "sample_data": True,
                "format": "coco",
                "data": {
                    "images": [{"id": 1, "file_name": "pkg_01.png", "width": 100, "height": 100}],
                    "categories": [{"id": 1, "name": "dent"}],
                    "annotations": [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [10, 10, 30, 30]}],
                },
            },
            "broken": {
                "sample_data": True,
                "format": "coco",
                "data": {"images": [{"id": 1, "file_name": "pkg_01.png", "width": 100, "height": 100}], "categories": [], "annotations": [{"id": 1, "image_id": 999, "category_id": 1, "bbox": [-5, 0, 0, 0]}]},
            },
        },
        "audio-classification": {
            "sample": {"sample_data": True, "format": "wav", "channels": 1, "sample_rate": 16000, "label": "healthy_motor"},
            "broken": {"sample_data": True, "format": "wav", "raw_bytes_hex": "deadbeef", "expected_error": "not a valid WAV"},
        },
        "text-classification": {
            "sample": {"sample_data": True, "format": "csv", "content": "message,category\nBox arrived dented,damage\nLabel missing on box,missing_label\n"},
            "broken": {"sample_data": True, "format": "csv", "content": "message,category\n,damage\nOnly text no label,\n"},
        },
        "tabular-prediction": {
            "sample": {"sample_data": True, "format": "csv", "content": "weight_kg,zone,delayed\n1.2,north,no\n9.5,south,yes\n"},
            "broken": {"sample_data": True, "format": "csv", "content": "only_header_no_rows\n"},
        },
        "signal-classification": {
            "sample": {"sample_data": True, "format": "wide_csv", "content": "series,t0,t1,t2,label\ns1,0.1,0.2,0.1,normal\ns2,0.9,1.2,1.5,fault\n"},
            "broken": {"sample_data": True, "format": "wide_csv", "content": "series,t0,label\ns1,not_a_number,normal\n"},
        },
        "document-fields": {
            "sample": {"sample_data": True, "format": "csv", "content": "invoice_id,amount,due_date\nINV-1,120.50,2026-12-31\n"},
            "broken": {"sample_data": True, "format": "csv", "content": "invoice_id,amount,due_date\nINV-1,not_a_number,bad-date\n"},
        },
        "handwriting-ocr": {
            "sample": {"sample_data": True, "format": "transcript", "label": "transcript", "text": "Batch 42 approved"},
            "broken": {"sample_data": True, "format": "transcript", "label": "wrong_label", "text": ""},
        },
    }
    if recipe_key not in fixtures:
        raise LifecycleError(f"No fixtures registered for recipe {recipe_key!r}.", 404)
    return {"recipe": recipe_key, **fixtures[recipe_key]}
