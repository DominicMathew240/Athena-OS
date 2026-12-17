"""P1 Multimodal runtimes & guided data mappers (Master Tasks F01 Sounds, F02 Text, F03 Spreadsheets)."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import struct
import uuid
import wave
from collections import Counter
from typing import Any

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from . import permissions
from .models import Asset, ModelVersion, Project
from .training import get_backend
from .training.lifecycle import LifecycleError, verify_artifact

ID_COLUMN_PATTERN = re.compile(r"(^id$|_id$|^uuid$|^guid$|^pk$|^row_?num|^index$|^email$|^phone$)", re.IGNORECASE)
LEAKAGE_COLUMN_PATTERN = re.compile(
    r"(outcome|final_|resolved|closed_at|settled|approved_at|actual_|ground_truth|post_)",
    re.IGNORECASE,
)
BACKGROUND_CLASS_HINTS = ("background", "noise", "normal", "ambient", "quiet", "silence", "healthy", "ordinary")


# -- F01: Sounds (audio-classification) ------------------------------------------------------


def audio_waveform_summary(raw_wav_bytes: bytes, *, num_buckets: int = 48) -> dict[str, Any]:
    """Compute WAV metadata and downsampled peak waveform buckets for UI playback preview."""
    try:
        with wave.open(io.BytesIO(raw_wav_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()
            frames = wf.readframes(n_frames)
    except Exception as exc:  # noqa: BLE001
        raise LifecycleError(f"Could not read WAV audio: {exc}", 400) from None

    if sample_rate <= 0 or n_frames <= 0:
        raise LifecycleError("WAV file contains no audio frames.", 400)
    duration_seconds = round(n_frames / float(sample_rate), 3)

    peaks: list[float] = []
    if sample_width == 2:
        total_samples = len(frames) // 2
        if total_samples > 0:
            samples = struct.unpack(f"<{total_samples}h", frames[: total_samples * 2])
            step = max(1, len(samples) // num_buckets)
            for i in range(0, len(samples), step):
                chunk = samples[i : i + step]
                peaks.append(round(max(abs(s) for s in chunk) / 32768.0, 4))
    else:
        peaks = [0.0] * min(num_buckets, max(1, n_frames))

    return {
        "channels": channels,
        "sample_width_bytes": sample_width,
        "sample_rate_hz": sample_rate,
        "duration_seconds": duration_seconds,
        "waveform_peaks": peaks[:num_buckets],
    }


def audio_recording_splits(project: Project, *, seed: int = 42) -> dict[str, Any]:
    """F01: Keep clips from the same source recording in the same split; warn if no background noise class."""
    if project.modality != "audio":
        raise LifecycleError("Recording-level splits apply only to audio projects.", 400)

    labels_lower = [str(lbl).lower() for lbl in (project.labels or [])]
    has_background = any(any(hint in lbl for hint in BACKGROUND_CLASS_HINTS) for lbl in labels_lower)

    groups: list[str] = []
    seen: set[str] = set()
    for asset in project.assets.order_by("created_at", "id"):
        meta = asset.metadata or {}
        rec = str(meta.get("source_recording") or meta.get("capture_group") or f"clip-{asset.id}")
        if rec not in seen:
            seen.add(rec)
            groups.append(rec)

    if len(groups) < 3:
        raise LifecycleError("Need at least 3 distinct recordings to split into train, val, and test without leakage.", 409)

    ordered = sorted(groups, key=lambda g: hashlib.sha256(f"{seed}:{g}".encode()).hexdigest())
    n = len(ordered)
    test_n = max(1, round(n * 0.2))
    val_n = max(1, round(n * 0.2))
    assignments: dict[str, str] = {}
    for g in ordered[:test_n]:
        assignments[g] = "test"
    for g in ordered[test_n : test_n + val_n]:
        assignments[g] = "val"
    for g in ordered[test_n + val_n :]:
        assignments[g] = "train"

    for asset in project.assets.all():
        meta = dict(asset.metadata or {})
        rec = str(meta.get("source_recording") or meta.get("capture_group") or f"clip-{asset.id}")
        if rec in assignments:
            meta["recording_split"] = assignments[rec]
            meta["recording_split_seed"] = int(seed)
            asset.metadata = meta
            asset.save(update_fields=("metadata",))

    warnings = []
    if not has_background:
        warnings.append(
            "Consider adding an ordinary background-noise class (e.g. 'background_noise' or 'healthy_normal') "
            "so Athena learns when nothing unusual is happening."
        )
    counts = {s: sum(1 for v in assignments.values() if v == s) for s in ("train", "val", "test")}
    return {"seed": int(seed), "recording_count": len(assignments), "split_counts": counts, "warnings": warnings}


def predict_audio_clip(
    project: Project,
    user,
    raw_wav_bytes: bytes,
    *,
    model: ModelVersion | None = None,
    backend=None,
) -> dict[str, Any]:
    """F01: Try one fresh WAV clip against the project's approved audio model."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    if project.modality != "audio":
        raise LifecycleError("This runtime accepts WAV clips only for audio projects.", 400)

    waveform = audio_waveform_summary(raw_wav_bytes)
    model = model or project.model_versions.filter(stage=ModelVersion.APPROVED).order_by("-version").first()
    if model is None:
        raise LifecycleError("Approve an audio model version before testing a new clip.", 409)

    artifact = verify_artifact(model) if backend is None else None
    backend = backend or get_backend(model.backend)
    if hasattr(backend, "predict_clip"):
        pred = backend.predict_clip(artifact, raw_wav_bytes)
    elif hasattr(backend, "predict"):
        pred = backend.predict(artifact, raw_wav_bytes, {})
    else:
        raise LifecycleError(f"Backend {model.backend!r} does not implement audio clip prediction.", 501)

    eval_data = model.evaluation if isinstance(model.evaluation, dict) else {}
    return {
        "project_id": str(project.id),
        "model_version_id": str(model.id),
        "model_version": model.version,
        "waveform": waveform,
        "prediction": pred,
        "confused_classes": eval_data.get("confused_pairs") or [],
        "human_review_required": True,
    }


# -- F02: Text (text-classification) ---------------------------------------------------------


def preview_text_csv_mapping(
    raw_bytes: bytes,
    *,
    text_column: str | None = None,
    label_column: str | None = None,
    group_column: str | None = None,
) -> dict[str, Any]:
    """F02: Map everyday CSV headers (e.g. message,category) to text,label, flag bad rows, and group conversations."""
    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LifecycleError("CSV file must be UTF-8 encoded.", 400) from None

    reader = csv.DictReader(io.StringIO(decoded))
    headers = list(reader.fieldnames or [])
    if not headers:
        raise LifecycleError("CSV file has no header row.", 400)

    def _pick(explicit, candidates):
        if explicit:
            if explicit not in headers:
                raise LifecycleError(f"Column {explicit!r} was not found in CSV headers ({', '.join(headers)}).", 400)
            return explicit
        lower_map = {h.strip().lower(): h for h in headers}
        for c in candidates:
            if c in lower_map:
                return lower_map[c]
        return headers[0]

    chosen_text = _pick(text_column, ("text", "message", "body", "comment", "content", "description", "subject"))
    chosen_label = _pick(label_column, ("label", "category", "topic", "class", "outcome", "tag", "intent"))
    if chosen_label == chosen_text and len(headers) > 1:
        chosen_label = headers[1]
    chosen_group = group_column if (group_column and group_column in headers) else None

    valid_rows: list[dict[str, str]] = []
    bad_rows: list[dict[str, Any]] = []
    label_counts: Counter[str] = Counter()
    groups: set[str] = set()

    for idx, row in enumerate(reader, start=2):
        txt = (row.get(chosen_text) or "").strip()
        lbl = (row.get(chosen_label) or "").strip()
        if not txt or not lbl:
            bad_rows.append(
                {
                    "row_number": idx,
                    "reason": "Missing text" if not txt else "Missing label",
                }
            )
            continue
        grp = (row.get(chosen_group) or "").strip() if chosen_group else hashlib.sha256(txt.lower()[:64].encode()).hexdigest()[:12]
        groups.add(grp)
        label_counts[lbl] += 1
        valid_rows.append({"text": txt, "label": lbl, "group": grp})

    return {
        "headers": headers,
        "mapping": {"text_column": chosen_text, "label_column": chosen_label, "group_column": chosen_group},
        "valid_count": len(valid_rows),
        "bad_count": len(bad_rows),
        "bad_rows": bad_rows[:25],
        "group_count": len(groups),
        "label_counts": dict(label_counts),
        "preview": valid_rows[:10],
    }


def import_mapped_text_csv(
    project: Project,
    user,
    raw_bytes: bytes,
    *,
    text_column: str | None = None,
    label_column: str | None = None,
    group_column: str | None = None,
    filename: str = "messages.csv",
) -> dict[str, Any]:
    """F02: Convert mapped CSV (or pasted messages) to canonical text,label CSV while preserving original provenance."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    if project.modality != "text":
        raise LifecycleError("Text mapping applies only to text projects.", 400)

    preview = preview_text_csv_mapping(
        raw_bytes, text_column=text_column, label_column=label_column, group_column=group_column
    )
    if preview["valid_count"] == 0:
        raise LifecycleError("No valid rows found after applying this column mapping.", 400)

    # Re-read all valid rows into canonical text,label CSV
    decoded = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(decoded))
    t_col = preview["mapping"]["text_column"]
    l_col = preview["mapping"]["label_column"]
    out_buf = io.StringIO()
    writer = csv.writer(out_buf)
    writer.writerow(["text", "label"])
    for row in reader:
        t = (row.get(t_col) or "").strip()
        l = (row.get(l_col) or "").strip()
        if t and l:
            writer.writerow([t, l])
    canonical_bytes = out_buf.getvalue().encode("utf-8")

    # Preserve raw file alongside normalized file
    raw_key = default_storage.save(f"projects/{project.id}/raw/{uuid.uuid4().hex}_{filename}", ContentFile(raw_bytes))
    norm_key = default_storage.save(f"projects/{project.id}/assets/{uuid.uuid4().hex}.csv", ContentFile(canonical_bytes))
    asset = Asset.objects.create(
        project=project,
        filename=filename[:255],
        storage_key=norm_key,
        content_type="text/csv",
        sha256=hashlib.sha256(canonical_bytes).hexdigest(),
        size_bytes=len(canonical_bytes),
        width=0,
        height=0,
        metadata={
            "raw_storage_key": raw_key,
            "raw_sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "column_mapping": preview["mapping"],
            "valid_rows": preview["valid_count"],
            "bad_rows_skipped": preview["bad_count"],
            "group_count": preview["group_count"],
        },
    )
    if not project.labels:
        project.labels = sorted(preview["label_counts"].keys())
        project.save(update_fields=("labels",))
    return {"asset_id": str(asset.id), "preview": preview}


def predict_text_message(
    project: Project,
    user,
    message: str,
    *,
    model: ModelVersion | None = None,
    backend=None,
) -> dict[str, Any]:
    """F02: Try one new message against the project's approved text-classification model."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    if project.modality != "text":
        raise LifecycleError("This runtime accepts messages only for text projects.", 400)
    text = str(message or "").strip()
    if not text:
        raise LifecycleError("Enter a message to classify.", 400)

    model = model or project.model_versions.filter(stage=ModelVersion.APPROVED).order_by("-version").first()
    if model is None:
        raise LifecycleError("Approve a text model version before testing a new message.", 409)

    artifact = verify_artifact(model) if backend is None else None
    backend = backend or get_backend(model.backend)
    if hasattr(backend, "predict_text"):
        pred = backend.predict_text(artifact, text)
    elif hasattr(backend, "predict"):
        pred = backend.predict(artifact, text, {})
    else:
        raise LifecycleError(f"Backend {model.backend!r} does not implement text prediction.", 501)

    eval_data = model.evaluation if isinstance(model.evaluation, dict) else {}
    return {
        "project_id": str(project.id),
        "model_version_id": str(model.id),
        "model_version": model.version,
        "input_text": text,
        "prediction": pred,
        "confused_categories": eval_data.get("confused_pairs") or [],
        "human_review_required": True,
    }


# -- F03: Spreadsheets (tabular-prediction) --------------------------------------------------


def _read_tabular_rows(raw_bytes: bytes, filename: str) -> tuple[list[str], list[dict[str, Any]]]:
    lower = filename.lower()
    if lower.endswith(".xlsx"):
        try:
            import openpyxl
        except ImportError:
            raise LifecycleError(
                "Excel (.xlsx) support requires openpyxl. Install openpyxl or upload a CSV file instead.",
                400,
            ) from None
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        headers = [str(c).strip() if c is not None else "" for c in next(rows_iter, ())]
        headers = [h for h in headers if h]
        rows = []
        for raw_row in rows_iter:
            if not any(v is not None and str(v).strip() != "" for v in raw_row):
                continue
            rows.append({headers[i]: ("" if i >= len(raw_row) or raw_row[i] is None else str(raw_row[i]).strip()) for i in range(len(headers))})
        return headers, rows

    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LifecycleError("CSV file must be UTF-8 encoded.", 400) from None
    reader = csv.DictReader(io.StringIO(decoded))
    headers = [h.strip() for h in (reader.fieldnames or []) if h and h.strip()]
    rows = [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in reader]
    return headers, rows


def preview_tabular_schema(
    raw_bytes: bytes,
    *,
    filename: str = "data.csv",
    target_column: str | None = None,
) -> dict[str, Any]:
    """F03: Preview CSV/XLSX, detect category vs numeric target, and warn on identifier/leakage columns."""
    headers, rows = _read_tabular_rows(raw_bytes, filename)
    if not headers or not rows:
        raise LifecycleError("Spreadsheet has no data rows.", 400)

    chosen_target = target_column if (target_column and target_column in headers) else headers[-1]
    warnings: list[dict[str, str]] = []
    feature_columns: list[str] = []

    for col in headers:
        if col == chosen_target:
            continue
        feature_columns.append(col)
        values = [r.get(col, "") for r in rows if r.get(col, "") != ""]
        unique_ratio = (len(set(values)) / len(values)) if values else 0.0
        if ID_COLUMN_PATTERN.search(col) or (len(values) >= 10 and unique_ratio >= 0.95 and not _is_numeric_series(values)):
            warnings.append(
                {
                    "column": col,
                    "kind": "identifier",
                    "message": f"'{col}' looks like an identifier column. Exclude it from features so Athena does not memorise IDs.",
                }
            )
        elif LEAKAGE_COLUMN_PATTERN.search(col):
            warnings.append(
                {
                    "column": col,
                    "kind": "post_outcome_leakage",
                    "message": f"'{col}' may only be known after the outcome. Check whether it is available at prediction time.",
                }
            )

    target_vals = [r.get(chosen_target, "") for r in rows if r.get(chosen_target, "") != ""]
    is_numeric = _is_numeric_series(target_vals)
    unique_targets = sorted(set(target_vals))
    problem_type = "regression" if (is_numeric and len(unique_targets) > 10) else "classification"

    return {
        "headers": headers,
        "row_count": len(rows),
        "target_column": chosen_target,
        "feature_columns": feature_columns,
        "problem_type": problem_type,
        "target_categories": unique_targets[:50] if problem_type == "classification" else [],
        "warnings": warnings,
        "example_row": rows[0],
    }


def _is_numeric_series(values: list[str]) -> bool:
    if not values:
        return False
    for v in values[:200]:
        try:
            f = float(v)
            if not math.isfinite(f):
                return False
        except (TypeError, ValueError):
            return False
    return True


def predict_tabular_row(
    project: Project,
    user,
    row: dict[str, Any],
    *,
    model: ModelVersion | None = None,
    backend=None,
) -> dict[str, Any]:
    """F03: Predict one new spreadsheet row (without the answer column) using the approved tabular model."""
    if not permissions.can(user, permissions.LABEL, project):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user, project), permissions.LABEL), 403)
    if project.modality != "table":
        raise LifecycleError("This runtime accepts spreadsheet rows only for table projects.", 400)
    if not isinstance(row, dict) or not row:
        raise LifecycleError("Provide a non-empty JSON object of feature values for the new row.", 400)

    model = model or project.model_versions.filter(stage=ModelVersion.APPROVED).order_by("-version").first()
    if model is None:
        raise LifecycleError("Approve a spreadsheet model version before predicting a new row.", 409)

    artifact = verify_artifact(model) if backend is None else None
    backend = backend or get_backend(model.backend)
    if hasattr(backend, "predict_row"):
        pred = backend.predict_row(artifact, row)
    elif hasattr(backend, "predict"):
        pred = backend.predict(artifact, row, {})
    else:
        raise LifecycleError(f"Backend {model.backend!r} does not implement tabular row prediction.", 501)

    eval_data = model.evaluation if isinstance(model.evaluation, dict) else {}
    return {
        "project_id": str(project.id),
        "model_version_id": str(model.id),
        "model_version": model.version,
        "input_row": row,
        "prediction": pred,
        "typical_error": eval_data.get("mae") or eval_data.get("rmse"),
        "correct_counts": eval_data.get("correct_counts"),
        "human_review_required": True,
    }
