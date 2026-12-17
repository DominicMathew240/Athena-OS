"""P2 Handwriting/Speech, Video/Spatial Governance, and Platform Plugin Contracts (Master Tasks G03–G05)."""

from __future__ import annotations

import hashlib
from typing import Any

from . import permissions
from .models import CaseReview, ModelEvent, RoleChange, WorkflowEvent
from .training.lifecycle import LifecycleError

PLUGIN_CONTRACT_VERSION = "1.0"
PLUGIN_CAPABILITIES = ("import", "annotation", "training", "evaluation", "runtime")


# -- G03: Handwriting OCR CER/WER, Documents & Consented Speech ------------------------------


def _levenshtein(seq_a: list[str], seq_b: list[str]) -> int:
    m, n = len(seq_a), len(seq_b)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            temp = dp[j]
            cost = 0 if seq_a[i - 1] == seq_b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = temp
    return dp[n]


def compute_cer_wer(reference: str, hypothesis: str) -> dict[str, Any]:
    """G03: Character Error Rate (CER) and Word Error Rate (WER) for OCR and speech transcripts."""
    ref_chars = list(str(reference or "").strip())
    hyp_chars = list(str(hypothesis or "").strip())
    ref_words = str(reference or "").strip().split()
    hyp_words = str(hypothesis or "").strip().split()

    cer = (_levenshtein(ref_chars, hyp_chars) / len(ref_chars)) if ref_chars else (0.0 if not hyp_chars else 1.0)
    wer = (_levenshtein(ref_words, hyp_words) / len(ref_words)) if ref_words else (0.0 if not hyp_words else 1.0)
    return {
        "cer": round(cer, 4),
        "wer": round(wer, 4),
        "reference_chars": len(ref_chars),
        "reference_words": len(ref_words),
    }


def validate_consented_speech_recording(payload: dict[str, Any]) -> dict[str, Any]:
    """G03: Enforce explicit speaker consent, speaker_id (for speaker-independent splits), and transcript timing."""
    if not isinstance(payload, dict):
        raise LifecycleError("Speech recording metadata must be a JSON object.", 400)
    if payload.get("consent_recorded") is not True:
        raise LifecycleError("Speech recordings require explicit recorded speaker consent (consent_recorded=true).", 400)
    speaker_id = str(payload.get("speaker_id") or "").strip()
    if not speaker_id:
        raise LifecycleError("speaker_id is required so train/test splits stay speaker-independent.", 400)
    segments = payload.get("segments") or []
    if not isinstance(segments, list) or not segments:
        raise LifecycleError("Provide at least one timed transcript segment ({start_s, end_s, text}).", 400)
    normalized = []
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise LifecycleError(f"Segment {idx} must be an object.", 400)
        start_s = float(seg.get("start_s", -1))
        end_s = float(seg.get("end_s", -1))
        text = str(seg.get("text") or "").strip()
        if start_s < 0 or end_s <= start_s or not text:
            raise LifecycleError(f"Segment {idx} must have 0 <= start_s < end_s and non-empty text.", 400)
        normalized.append({"start_s": round(start_s, 3), "end_s": round(end_s, 3), "text": text})
    return {
        "consent_recorded": True,
        "speaker_id": speaker_id,
        "speaker_group_hash": hashlib.sha256(speaker_id.encode()).hexdigest()[:16],
        "segments": normalized,
    }


# -- G04: Video & Spatial Governance (Face Detection vs Identity Recognition Gate) -----------


def validate_spatial_task_policy(config: dict[str, Any]) -> dict[str, Any]:
    """G04: Keep face detection strictly separate from identity recognition, and gate any identity
    recognition capability on consent, retention, access, and bias review."""
    if not isinstance(config, dict):
        raise LifecycleError("Spatial task policy must be a JSON object.", 400)
    task_kind = str(config.get("task_kind") or "").strip().lower()
    allowed = {
        "people_counting",
        "parking",
        "segmentation",
        "keypoints",
        "gestures",
        "thermal",
        "depth",
        "point_cloud",
        "face_detection",
        "identity_recognition",
    }
    if task_kind not in allowed:
        raise LifecycleError(f"Unsupported spatial task_kind {task_kind!r}.", 400)

    if task_kind in ("people_counting", "parking"):
        return {
            "task_kind": task_kind,
            "route": "/operations",
            "identity_gated": False,
            "allowed": True,
            "note": "People counting and parking stay on the dedicated operations path.",
        }

    if task_kind == "identity_recognition":
        missing = []
        if config.get("consent_verified") is not True:
            missing.append("consent_verified")
        if not isinstance(config.get("retention_days"), int) or config["retention_days"] <= 0:
            missing.append("retention_days")
        if not str(config.get("access_policy") or "").strip():
            missing.append("access_policy")
        if config.get("bias_review_completed") is not True:
            missing.append("bias_review_completed")
        if missing:
            raise LifecycleError(
                "Identity recognition is gated and cannot be enabled until these governance requirements are recorded: "
                + ", ".join(missing),
                403,
            )
        return {
            "task_kind": task_kind,
            "identity_gated": True,
            "allowed": True,
            "governance_verified": True,
        }

    return {
        "task_kind": task_kind,
        "identity_gated": False,
        "allowed": True,
        "note": "Face detection stays separate from identity recognition." if task_kind == "face_detection" else "Approved spatial task.",
    }


# -- G05: Versioned Plugin Contracts & Admin Audit Export ------------------------------------


def validate_external_plugin(plugin: Any) -> dict[str, Any]:
    """G05: Validate a third-party plugin against the versioned v1 contract."""
    contract_ver = getattr(plugin, "contract_version", None)
    if contract_ver != PLUGIN_CONTRACT_VERSION:
        raise LifecycleError(
            f"Plugin contract_version must be {PLUGIN_CONTRACT_VERSION!r}, got {contract_ver!r}.",
            400,
        )
    plugin_id = str(getattr(plugin, "plugin_id", "") or "").strip()
    if not plugin_id:
        raise LifecycleError("Plugin must define a non-empty plugin_id.", 400)
    declared = tuple(getattr(plugin, "capabilities", ()) or ())
    unknown = set(declared) - set(PLUGIN_CAPABILITIES)
    if not declared or unknown:
        raise LifecycleError(
            f"Plugin capabilities must be drawn from {', '.join(PLUGIN_CAPABILITIES)}.",
            400,
        )
    method_map = {
        "import": "validate_import",
        "annotation": "validate_annotation",
        "training": "train",
        "evaluation": "evaluate",
        "runtime": "predict",
    }
    missing_methods = [method_map[c] for c in declared if not callable(getattr(plugin, method_map[c], None))]
    if missing_methods:
        raise LifecycleError(f"Plugin {plugin_id!r} is missing required methods: {', '.join(missing_methods)}.", 400)

    return {
        "plugin_id": plugin_id,
        "contract_version": contract_ver,
        "capabilities": list(declared),
        "valid": True,
    }


def build_audit_export(user, *, limit: int = 200) -> dict[str, Any]:
    """G05: Administrator-only audit export covering role changes, workflow events, case reviews, and model events."""
    if not permissions.can(user, permissions.ADMIN):
        raise LifecycleError(permissions.ADMIN_MESSAGE, 403)
    return {
        "schema_version": "athena.audit-export/1",
        "contract_version": PLUGIN_CONTRACT_VERSION,
        "role_changes": [
            {
                "id": str(r.id),
                "created_at": r.created_at.isoformat(),
                "note": getattr(r, "note", ""),
            }
            for r in RoleChange.objects.order_by("-created_at")[:limit]
        ],
        "model_events": [
            {
                "id": str(e.id),
                "project_id": str(e.project_id),
                "kind": e.kind,
                "from_state": e.from_state,
                "to_state": e.to_state,
                "note": e.note,
                "actor": f"u{e.actor_id_snapshot}" if e.actor_id_snapshot else None,
                "created_at": e.created_at.isoformat(),
            }
            for e in ModelEvent.objects.order_by("-created_at")[:limit]
        ],
        "workflow_events": [
            {
                "id": str(e.id),
                "workflow_id": str(e.workflow_id),
                "kind": e.kind,
                "note": e.note,
                "actor": f"u{e.actor_id_snapshot}" if e.actor_id_snapshot else None,
                "created_at": e.created_at.isoformat(),
            }
            for e in WorkflowEvent.objects.order_by("-created_at")[:limit]
        ],
        "case_reviews": [
            {
                "id": str(r.id),
                "case_run_id": str(r.case_run_id),
                "action": r.action,
                "outcome": r.outcome,
                "note": r.note,
                "actor": f"u{r.actor_id_snapshot}" if r.actor_id_snapshot else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in CaseReview.objects.order_by("-created_at")[:limit]
        ],
    }
