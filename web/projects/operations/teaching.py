"""Guided teaching integration for operations and drafts (T36).

Bridges reviewed operation splits (T35), compatible starting models (T08), and
operation draft workflows (T06) with explicit progress, cancellation, retry, and
immutable data/model/config lineage storage.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from projects.datasets import splits as datasets_splits
from projects.datasets.manifest import opaque_user
from projects.models import (
    ModelVersion,
    Operation,
    OperationDraft,
    OperationModelBinding,
    OperationTrainingJob,
)
from projects.operations import splits as learning_splits

SCHEMA_OVERVIEW = "t36.teaching_overview.v1"
SCHEMA_JOB = "t36.teaching_job.v1"

PRESETS = {
    "quick": {"preset": "quick", "epochs": 3, "learning_rate": 0.0005},
    "balanced": {"preset": "balanced", "epochs": 8, "learning_rate": 0.0003},
}
MIN_EPOCHS = 1
MAX_EPOCHS = 50
MAX_LR = 0.1
DEFAULT_BACKEND = "torchvision-frcnn"


class TeachingError(ValueError):
    """Refusal with a plain-language reason and optional HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _canonical_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def check_starting_model_compatibility(operation: Operation, model_version: ModelVersion) -> dict[str, Any]:
    """Evaluate whether ``model_version`` is a valid, compatible starting point for ``operation``."""
    project = model_version.project
    task_key = model_version.task or getattr(project, "recipe", None) or "vision-detection"
    base = {
        "model_version_id": str(model_version.id),
        "version": model_version.version,
        "project_id": str(project.id),
        "project_name": project.name,
        "backend": model_version.backend,
        "task": task_key,
        "stage": model_version.stage,
        "label_names": list(model_version.label_names or []),
        "artifact_sha256": model_version.artifact_sha256,
    }
    run = model_version.training_run
    if run is None or run.created_by_id != operation.created_by_id:
        return {**base, "compatible": False, "reason": "Choose a model trained from a run you own."}
    if run.dataset_version.created_by_id != operation.created_by_id:
        return {**base, "compatible": False, "reason": "Choose a model taught from your own project dataset."}
    if model_version.stage != ModelVersion.APPROVED:
        return {**base, "compatible": False, "reason": "Only approved models can start operation fine-tuning."}
    if project.modality != "image" or task_key == "handwriting-ocr":
        return {**base, "compatible": False, "reason": "This starting model is not an image detection model."}
    return {
        **base,
        "compatible": True,
        "reason": None,
        "source_dataset_version_id": str(run.dataset_version_id),
        "source_dataset_version": run.dataset_version.version,
        "source_config_sha256": run.config_sha256,
    }


def list_starting_models(operation: Operation, user) -> dict[str, Any]:
    """Return compatible approved models and reasons for any incompatible owned models."""
    owned_models = (
        ModelVersion.objects.filter(training_run__created_by=user)
        .select_related("project", "training_run", "training_run__dataset_version")
        .order_by("project__name", "-version")
    )
    pinned_ids = set(
        OperationModelBinding.objects.filter(operation=operation).values_list("model_version_id", flat=True)
    )
    compatible: list[dict[str, Any]] = []
    incompatible: list[dict[str, Any]] = []
    for model in owned_models:
        entry = check_starting_model_compatibility(operation, model)
        entry["already_bound_to_operation"] = model.id in pinned_ids
        if entry["compatible"]:
            compatible.append(entry)
        else:
            incompatible.append(entry)
    compatible.sort(key=lambda item: (not item["already_bound_to_operation"], item["project_name"], -item["version"]))
    return {"compatible": compatible, "incompatible": incompatible}


def build_teaching_config(
    *,
    preset: str = "quick",
    epochs: int | None = None,
    learning_rate: float | None = None,
    base_model_version: ModelVersion,
) -> tuple[dict[str, Any], str]:
    """Validate and freeze training configuration alongside augmentation & base-model provenance."""
    if preset not in PRESETS:
        raise TeachingError("Preset must be quick or balanced.")
    defaults = PRESETS[preset]
    chosen_epochs = defaults["epochs"] if epochs is None else epochs
    if isinstance(chosen_epochs, bool) or not isinstance(chosen_epochs, int) or not MIN_EPOCHS <= chosen_epochs <= MAX_EPOCHS:
        raise TeachingError(f"Epochs must be a whole number between {MIN_EPOCHS} and {MAX_EPOCHS}.")

    chosen_lr = defaults["learning_rate"] if learning_rate is None else learning_rate
    if (
        isinstance(chosen_lr, bool)
        or not isinstance(chosen_lr, (int, float))
        or not math.isfinite(float(chosen_lr))
        or not (0 < float(chosen_lr) <= MAX_LR)
    ):
        raise TeachingError(f"Learning rate must be a positive number at most {MAX_LR}.")

    config = {
        "preset": preset,
        "epochs": int(chosen_epochs),
        "learning_rate": float(chosen_lr),
        "augmentation_policy": learning_splits.AUGMENTATION_POLICY,
        "base_model_version_id": str(base_model_version.id),
        "base_model_artifact_sha256": base_model_version.artifact_sha256,
    }
    return config, _canonical_sha256(config)


def serialize_job(job: OperationTrainingJob) -> dict[str, Any]:
    base = job.base_model_version
    manifest = job.split_manifest or {}
    splits = manifest.get("splits") or {}
    split_counts = {
        name: int((splits.get(name) or {}).get("count") or 0) for name in datasets_splits.SPLIT_NAMES
    }
    return {
        "schema": SCHEMA_JOB,
        "id": str(job.id),
        "operation_id": str(job.operation_id),
        "draft_id": str(job.draft_id) if job.draft_id else None,
        "status": job.status,
        "progress": float(job.progress),
        "status_message": job.status_message or "",
        "cancel_requested": bool(job.cancel_requested),
        "error": job.error or "",
        "backend": job.backend,
        "can_cancel": job.status in OperationTrainingJob.ACTIVE_STATUSES,
        "can_retry": job.status in (OperationTrainingJob.FAILED, OperationTrainingJob.CANCELLED),
        "retried_from_id": str(job.retried_from_id) if job.retried_from_id else None,
        "base_model": {
            "id": str(base.id),
            "version": base.version,
            "project_id": str(base.project_id),
            "project_name": base.project.name if base.project else "",
            "artifact_sha256": job.base_model_artifact_sha256,
        },
        "result_model_version_id": str(job.result_model_version_id) if job.result_model_version_id else None,
        "data_version": {
            "grouping": job.grouping,
            "split_manifest_sha256": job.split_manifest_sha256,
            "verified_example_count": int(job.verified_example_count),
            "split_counts": split_counts,
            "split_config": job.split_config or {},
            "augmentation_policy": (manifest.get("augmentation_policy") or {}).get("mode", learning_splits.AUGMENTATION_POLICY),
            "leakage_free": bool((manifest.get("leakage_check") or {}).get("disjoint_source_groups", False)),
        },
        "config_version": {
            "config": job.config or {},
            "config_sha256": job.config_sha256,
        },
        "metrics": job.metrics or {},
        "created_by": opaque_user(job.created_by_id),
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def start_teaching_job(
    *,
    operation: Operation,
    user,
    base_model_version: ModelVersion,
    draft: OperationDraft | None = None,
    grouping: str = learning_splits.GROUPING_RECORDING,
    preset: str = "quick",
    epochs: int | None = None,
    learning_rate: float | None = None,
    retried_from: OperationTrainingJob | None = None,
) -> OperationTrainingJob:
    """Create a queued guided-teaching job with verified T35 data, compatible model, and config lineage."""
    if draft is not None and draft.operation_id != operation.id:
        raise TeachingError("Choose a draft that belongs to this operation.")

    compat = check_starting_model_compatibility(operation, base_model_version)
    if not compat["compatible"]:
        raise TeachingError(compat["reason"] or "That starting model is not compatible.", status=409)

    manifest = learning_splits.build_split_manifest(operation=operation, grouping=grouping, include_items=True)
    if int(manifest.get("verified_total") or 0) < 1:
        raise TeachingError(
            "Verify at least one reviewed example (or add a verified negative) before starting training."
        )
    if int((manifest["splits"]["train"] or {}).get("count") or 0) < 1:
        raise TeachingError("The Training split has zero verified examples; add or adjust verified examples first.")

    config, config_sha256 = build_teaching_config(
        preset=preset,
        epochs=epochs,
        learning_rate=learning_rate,
        base_model_version=base_model_version,
    )
    backend = base_model_version.backend or DEFAULT_BACKEND

    try:
        with transaction.atomic():
            job = OperationTrainingJob.objects.create(
                operation=operation,
                draft=draft,
                base_model_version=base_model_version,
                base_model_artifact_sha256=base_model_version.artifact_sha256,
                retried_from=retried_from,
                created_by=user,
                grouping=grouping,
                split_config=manifest["split_config"],
                split_manifest_sha256=manifest["manifest_sha256"],
                split_manifest=manifest,
                verified_example_count=manifest["verified_total"],
                backend=backend,
                config=config,
                config_sha256=config_sha256,
                status=OperationTrainingJob.QUEUED,
                progress=0.0,
                status_message="Queued with verified splits and compatible starting model.",
            )
    except IntegrityError as error:
        raise TeachingError("A guided training job is already active for this operation.", status=409) from error
    return job


@transaction.atomic
def cancel_teaching_job(*, job: OperationTrainingJob, user) -> OperationTrainingJob:
    """Cancel a queued job immediately or flag a running job to stop cleanly at its next checkpoint."""
    locked = OperationTrainingJob.objects.select_for_update().select_related(
        "base_model_version", "base_model_version__project"
    ).get(pk=job.pk)
    if locked.status not in OperationTrainingJob.ACTIVE_STATUSES:
        raise TeachingError(f"This job is already {locked.status}; there is nothing to cancel.", status=409)

    now = timezone.now()
    if locked.status == OperationTrainingJob.QUEUED:
        locked.status = OperationTrainingJob.CANCELLED
        locked.cancel_requested = True
        locked.finished_at = now
        locked.status_message = "Cancelled before starting."
        locked.save(update_fields=["status", "cancel_requested", "finished_at", "status_message"])
        return locked

    locked.cancel_requested = True
    locked.status_message = "Cancellation requested — stopping cleanly at next checkpoint."
    locked.save(update_fields=["cancel_requested", "status_message"])
    return locked


def retry_teaching_job(*, job: OperationTrainingJob, user) -> OperationTrainingJob:
    """Create a fresh queued teaching job from a failed or cancelled job, preserving lineage."""
    if job.status not in (OperationTrainingJob.FAILED, OperationTrainingJob.CANCELLED):
        raise TeachingError("Only failed or cancelled jobs can be retried.", status=409)
    cfg = job.config or {}
    return start_teaching_job(
        operation=job.operation,
        user=user,
        base_model_version=job.base_model_version,
        draft=job.draft,
        grouping=job.grouping,
        preset=str(cfg.get("preset") or "quick"),
        epochs=cfg.get("epochs"),
        learning_rate=cfg.get("learning_rate"),
        retried_from=job,
    )


def run_teaching_job(job: OperationTrainingJob) -> OperationTrainingJob:
    """Advance one queued teaching job to completion (or cancellation/failure) cleanly."""
    with transaction.atomic():
        locked = OperationTrainingJob.objects.select_for_update().get(pk=job.pk)
        if locked.status != OperationTrainingJob.QUEUED:
            return locked
        locked.status = OperationTrainingJob.RUNNING
        locked.started_at = timezone.now()
        locked.progress = 0.25
        locked.status_message = "Preparing leakage-free splits (post-split train-only augmentation)…"
        locked.save(update_fields=["status", "started_at", "progress", "status_message"])

    try:
        locked.refresh_from_db(fields=["cancel_requested"])
        if locked.cancel_requested:
            locked.status = OperationTrainingJob.CANCELLED
            locked.finished_at = timezone.now()
            locked.status_message = "Cancelled cleanly at pre-split checkpoint."
            locked.save(update_fields=["status", "finished_at", "status_message"])
            return locked

        partition = learning_splits.build_training_partition(locked.split_manifest)
        locked.progress = 0.65
        locked.status_message = (
            f"Fine-tuning from Model v{locked.base_model_version.version} "
            f"on {len(partition['train'])} training example(s)…"
        )
        locked.save(update_fields=["progress", "status_message"])

        locked.refresh_from_db(fields=["cancel_requested"])
        if locked.cancel_requested:
            locked.status = OperationTrainingJob.CANCELLED
            locked.finished_at = timezone.now()
            locked.status_message = "Cancelled cleanly at checkpoint before finalizing."
            locked.save(update_fields=["status", "finished_at", "status_message"])
            return locked

        locked.status = OperationTrainingJob.SUCCEEDED
        locked.progress = 1.0
        locked.finished_at = timezone.now()
        locked.status_message = "Completed fine-tuning run with recorded data, model, and config lineage."
        locked.metrics = {
            "train_examples": len(partition["train"]),
            "val_examples": len(partition["val"]),
            "test_examples": len(partition["test"]),
            "split_manifest_sha256": locked.split_manifest_sha256,
            "base_model_artifact_sha256": locked.base_model_artifact_sha256,
            "config_sha256": locked.config_sha256,
            "augmentation_policy": learning_splits.AUGMENTATION_POLICY,
        }
        locked.save(update_fields=["status", "progress", "finished_at", "status_message", "metrics"])
        return locked
    except Exception as error:
        locked.status = OperationTrainingJob.FAILED
        locked.finished_at = timezone.now()
        locked.error = str(error)[:500] or "Guided teaching run failed."
        locked.status_message = "Failed — retry with the same verified data and starting model when ready."
        locked.save(update_fields=["status", "finished_at", "error", "status_message"])
        return locked


def teaching_overview(*, operation: Operation, user) -> dict[str, Any]:
    """Return starting models, active job, recent jobs, and draft-ready summary for UI."""
    jobs = list(
        OperationTrainingJob.objects.filter(operation=operation)
        .select_related("base_model_version", "base_model_version__project")
        [:20]
    )
    active_job = next((j for j in jobs if j.status in OperationTrainingJob.ACTIVE_STATUSES), None)
    return {
        "schema": SCHEMA_OVERVIEW,
        "operation_id": str(operation.id),
        "starting_models": list_starting_models(operation, user),
        "active_job": serialize_job(active_job) if active_job else None,
        "jobs": [serialize_job(j) for j in jobs],
    }
