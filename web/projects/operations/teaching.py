"""Guided teaching integration for operations and drafts (T36).

Bridges reviewed operation splits (T35), compatible starting models (T08), and
operation draft workflows (T06) with explicit progress, cancellation, retry, and
immutable data/model/config lineage storage.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
from pathlib import Path
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from projects.datasets import splits as datasets_splits
from projects.datasets.manifest import opaque_user
from projects.models import (
    DatasetVersion,
    ModelEvent,
    ModelVersion,
    Operation,
    OperationDraft,
    OperationModelBinding,
    OperationTrainingJob,
    Project,
    TrainingRun,
)
from projects.operations import detection_dataset
from projects.operations import splits as learning_splits
from projects.training import get_backend, models_root
from projects.training.base import TrainingCancelled

SCHEMA_OVERVIEW = "t36.teaching_overview.v1"
SCHEMA_JOB = "t36.teaching_job.v1"

PRESETS = {
    "quick": {"preset": "quick", "epochs": 3, "learning_rate": 0.0005},
    "balanced": {"preset": "balanced", "epochs": 8, "learning_rate": 0.0003},
}
MIN_EPOCHS = 1
MAX_EPOCHS = 50
MAX_LR = 0.1
DEFAULT_BACKEND = "torchvision-fasterrcnn"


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
    from ..training.lifecycle import LifecycleError, verify_artifact

    try:
        verify_artifact(model_version)
    except (LifecycleError, OSError) as error:
        if "checksum" in str(error).lower():
            reason = "The approved starting model artifact does not match its recorded checksum. Re-train the model."
        else:
            reason = "The approved starting model artifact is missing or stored in an invalid location. Re-train the model."
        return {**base, "compatible": False, "reason": reason}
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
            "dataset_sha256": job.dataset_sha256,
            "dataset_manifest_sha256": job.dataset_manifest_sha256,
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

    try:
        dataset_artifact = detection_dataset.materialize_training_dataset(
            operation=operation, split_manifest=manifest
        )
    except detection_dataset.DatasetMaterializationError as error:
        raise TeachingError(str(error)) from error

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
                dataset_storage_key=dataset_artifact.storage_key,
                dataset_sha256=dataset_artifact.sha256,
                dataset_manifest_sha256=dataset_artifact.manifest_sha256,
                dataset_manifest=dataset_artifact.manifest,
                backend=backend,
                config=config,
                config_sha256=config_sha256,
                status=OperationTrainingJob.QUEUED,
                progress=0.0,
                status_message="Queued with verified splits and compatible starting model.",
            )
    except IntegrityError as error:
        from django.core.files.storage import default_storage

        default_storage.delete(dataset_artifact.storage_key)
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

        backend = get_backend(locked.backend)
        from projects.training.torchvision_frcnn import TorchvisionFasterRCNN

        if locked.backend != DEFAULT_BACKEND or not isinstance(backend, TorchvisionFasterRCNN):
            raise ValueError("Guided operation training requires the torchvision Faster R-CNN backend.")
        dataset_root = models_root().parent / "operation-training-scratch"
        dataset_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"{locked.id}-", dir=dataset_root) as scratch:
            scratch_root = Path(scratch)
            dataset_dir = scratch_root / "dataset"
            manifest, labels = detection_dataset.export_backend_dataset(
                storage_key=locked.dataset_storage_key,
                expected_sha256=locked.dataset_sha256,
                destination=dataset_dir,
            )
            if labels != list(locked.base_model_version.label_names):
                raise ValueError("The verified dataset labels do not exactly match the selected starting model.")
            if not backend.eval_items(dataset_dir, "test"):
                raise ValueError("The frozen session-aware split has no held-out test frames for evaluation.")

            from projects.training.lifecycle import verify_artifact

            initial_checkpoint = verify_artifact(locked.base_model_version)
            base_digest = hashlib.sha256(initial_checkpoint.read_bytes()).hexdigest()
            if base_digest != locked.base_model_artifact_sha256:
                raise ValueError("The selected starting model changed after the job was queued.")

            train_config = {
                "epochs": int(locked.config["epochs"]),
                "batch_size": 1,
                "learning_rate": float(locked.config["learning_rate"]),
                "seed": int(locked.config.get("seed", 0)),
                "threads": int(locked.config.get("threads", 0)),
                "pretrained": "none",
            }

            def cancelled() -> bool:
                locked.refresh_from_db(fields=["cancel_requested"])
                return locked.cancel_requested

            def report_progress(value: float, message: str) -> None:
                if cancelled():
                    return
                locked.progress = min(0.9, 0.25 + max(0.0, min(1.0, value)) * 0.65)
                locked.status_message = message[:1000]
                locked.save(update_fields=["progress", "status_message"])

            result = backend.train(
                dataset_dir,
                train_config,
                report_progress,
                cancelled,
                initial_checkpoint=initial_checkpoint,
            )
            if cancelled():
                raise TrainingCancelled("Training was cancelled before artifact registration.")
            if result.label_names != labels or not result.artifact_path.is_file():
                raise ValueError("The detector backend returned an invalid or incompatible model artifact.")

            test_items = backend.eval_items(dataset_dir, "test")
            evaluation = backend.evaluate(
                result.artifact_path,
                test_items,
                labels,
                {"confidence": 0.5, "max_boxes": 100},
            )
            output_path = models_root() / "operation-teaching" / str(locked.operation_id) / f"{locked.id}.pt"
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(result.artifact_path, output_path)
            artifact_digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
            artifact_size = output_path.stat().st_size
            relative_artifact = output_path.relative_to(models_root().parent).as_posix()
            split_counts = {split: len(manifest["samples"]) for split in ("train", "val", "test")}
            box_count = sum(len(sample["boxes"]) for sample in manifest["samples"])
            dataset_manifest_sha = locked.dataset_manifest_sha256
            run_config = {
                **train_config,
                "operation_training_job_id": str(locked.id),
                "base_model_version_id": str(locked.base_model_version_id),
                "base_model_artifact_sha256": base_digest,
                "split_manifest_sha256": locked.split_manifest_sha256,
                "dataset_sha256": locked.dataset_sha256,
            }
            with transaction.atomic():
                project = Project.objects.create(
                    name=f"{locked.operation.name} guided detector",
                    modality="image",
                    task="vision-detection",
                    recipe="vision-detection",
                    labels=labels,
                )
                dataset_version = DatasetVersion.objects.create(
                    project=project,
                    version=1,
                    created_by=locked.created_by,
                    label_names=labels,
                    image_count=len(manifest["samples"]),
                    box_count=box_count,
                    split_config=locked.split_config,
                    manifest=manifest,
                    manifest_sha256=dataset_manifest_sha,
                )
                training_run = TrainingRun.objects.create(
                    project=project,
                    dataset_version=dataset_version,
                    dataset_manifest_sha256=dataset_manifest_sha,
                    backend=locked.backend,
                    task="vision-detection",
                    annotation_kind="boxes",
                    config=run_config,
                    config_sha256=_canonical_sha256(run_config),
                    status=TrainingRun.SUCCEEDED,
                    progress=1.0,
                    metrics={**result.metrics, "held_out": evaluation, "split_counts": split_counts},
                    created_by=locked.created_by,
                    started_at=locked.started_at,
                    finished_at=timezone.now(),
                )
                model_version = ModelVersion.objects.create(
                    project=project,
                    version=1,
                    training_run=training_run,
                    backend=locked.backend,
                    task="vision-detection",
                    artifact_path=relative_artifact,
                    artifact_sha256=artifact_digest,
                    artifact_size_bytes=artifact_size,
                    label_names=labels,
                    evaluation=evaluation,
                    stage=ModelVersion.CANDIDATE,
                )
                ModelEvent.objects.create(
                    project=project,
                    model_version=model_version,
                    training_run=training_run,
                    kind="run_finished",
                    to_state=TrainingRun.SUCCEEDED,
                    note="Guided operation detector artifact registered as a candidate.",
                    actor=locked.created_by,
                    actor_id_snapshot=locked.created_by_id,
                )
                locked.refresh_from_db(fields=["cancel_requested"])
                if locked.cancel_requested:
                    raise TrainingCancelled("Training was cancelled before artifact registration completed.")
                locked.result_model_version = model_version
                locked.status = OperationTrainingJob.SUCCEEDED
                locked.progress = 1.0
                locked.metrics = {
                    **result.metrics,
                    "held_out": evaluation,
                    "split_counts": split_counts,
                    "dataset_sha256": locked.dataset_sha256,
                    "artifact_sha256": artifact_digest,
                    "model_version_id": str(model_version.id),
                }
                locked.finished_at = timezone.now()
                locked.status_message = "Detector trained, evaluated, and registered as a candidate model."
                locked.save(update_fields=[
                    "result_model_version", "status", "progress", "metrics", "finished_at", "status_message"
                ])
        return locked
    except TrainingCancelled as error:
        locked.status = OperationTrainingJob.CANCELLED
        locked.progress = 0.0
        locked.finished_at = timezone.now()
        locked.error = str(error)[:500]
        locked.status_message = "Training was cancelled; no model was registered."
        locked.save(update_fields=["status", "progress", "finished_at", "error", "status_message"])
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
