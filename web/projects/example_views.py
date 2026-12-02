"""Owner-scoped API for operation learning examples (T33)."""

from __future__ import annotations

import uuid

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .models import (
    ModelVersion,
    Operation,
    OperationDraft,
    OperationExecution,
    OperationLearningExample,
    OperationSourceRecording,
    OperationTrainingFrame,
    OperationTrainingJob,
)
from .operation_views import _error, _json_body, _no_store
from .operations import examples as learning_examples
from .operations import splits as learning_splits
from .operations import teaching as learning_teaching
from .operations import training_frames
from .permissions import access


def _owner_operation(request, operation_id) -> Operation:
    return get_object_or_404(Operation, id=operation_id, created_by=request.user)


@access(POST="label")
@require_http_methods(["GET", "POST"])
def operation_learning_examples(request: HttpRequest, operation_id):
    """List or create learning examples for one owned operation."""
    operation = _owner_operation(request, operation_id)
    if request.method == "GET":
        status = (request.GET.get("status") or "").strip() or None
        polarity = (request.GET.get("polarity") or "").strip() or None
        rows = learning_examples.list_examples(operation=operation, status=status, polarity=polarity)
        return _no_store(
            JsonResponse(
                {
                    "schema": "t33.learning_examples.v1",
                    "examples": [learning_examples.serialize_example(r) for r in rows],
                    "count": len(rows),
                }
            )
        )

    try:
        payload = _json_body(request)
        if not isinstance(payload, dict):
            raise ValueError("Send a JSON object.")
        time_pts = float(payload["time_pts"])
        polarity = str(payload.get("polarity") or "")
        selection_kind = str(payload.get("selection_kind") or OperationLearningExample.KIND_OPERATOR)
        # Prefer verified_negative when polarity is negative and caller asks for it.
        if payload.get("verified_negative") is True:
            selection_kind = OperationLearningExample.KIND_VERIFIED_NEGATIVE
            polarity = OperationLearningExample.POLARITY_NEGATIVE
        recording = None
        recording_id = payload.get("recording_id")
        if recording_id:
            try:
                rid = uuid.UUID(str(recording_id))
            except (ValueError, AttributeError, TypeError) as error:
                raise ValueError("Provide a valid source recording.") from error
            recording = OperationSourceRecording.objects.filter(id=rid, source=operation.source).first()
            if recording is None:
                raise ValueError("Choose a recording that belongs to this operation's source.")
        execution = None
        if payload.get("execution_id"):
            try:
                eid = uuid.UUID(str(payload["execution_id"]))
            except (ValueError, AttributeError, TypeError) as error:
                raise ValueError("Provide a valid operation run.") from error
            execution = OperationExecution.objects.filter(
                id=eid, bundle__operation=operation, created_by=request.user
            ).first()
            if execution is None:
                raise ValueError("That operation run was not found.")
        row, created = learning_examples.add_example(
            operation=operation,
            user=request.user,
            time_pts=time_pts,
            polarity=polarity,
            selection_kind=selection_kind,
            recording=recording,
            recording_sha256=(payload.get("recording_sha256") or None),
            execution=execution,
            event_identity=payload.get("event_identity") if isinstance(payload.get("event_identity"), dict) else {},
            evidence=payload.get("evidence") if isinstance(payload.get("evidence"), dict) else {},
            note=str(payload.get("note") or ""),
        )
    except KeyError:
        return _error("Provide time_pts and polarity.")
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not save that example.")

    return _no_store(
        JsonResponse(
            {"example": learning_examples.serialize_example(row), "created": created},
            status=201 if created else 200,
        )
    )


@access(POST="label")
@require_http_methods(["GET", "POST"])
def operation_training_frames(request: HttpRequest, operation_id):
    """List extracted stills or extract the source still for one learning example."""
    operation = _owner_operation(request, operation_id)
    if request.method == "GET":
        rows = OperationTrainingFrame.objects.filter(operation=operation).prefetch_related("boxes")
        return _no_store(JsonResponse({"frames": [training_frames.serialize_frame(row) for row in rows]}))
    try:
        payload = _json_body(request)
        if not isinstance(payload, dict) or set(payload) != {"example_id"}:
            raise ValueError("Provide the example_id to extract a frame for.")
        example = get_object_or_404(OperationLearningExample, id=payload["example_id"], operation=operation)
        frame, created = training_frames.extract_for_example(operation=operation, example=example, user=request.user)
    except training_frames.TrainingFrameError as error:
        return _error(str(error))
    return _no_store(
        JsonResponse(
            {"frame": training_frames.serialize_frame(frame), "created": created},
            status=201 if created else 200,
        )
    )


@access(POST="label")
@require_http_methods(["POST"])
def operation_training_frame_annotations(request: HttpRequest, frame_id):
    frame = get_object_or_404(
        OperationTrainingFrame.objects.select_related("operation", "example").prefetch_related("boxes"),
        id=frame_id,
        operation__created_by=request.user,
    )
    try:
        payload = _json_body(request)
        if not isinstance(payload, dict) or set(payload) != {"boxes"}:
            raise ValueError("Send the complete boxes list for this frame.")
        frame = training_frames.replace_boxes(frame=frame, user=request.user, boxes=payload["boxes"])
    except training_frames.TrainingFrameError as error:
        return _error(str(error))
    return _no_store(JsonResponse({"frame": training_frames.serialize_frame(frame)}))


@access(POST="train")
@require_http_methods(["POST"])
def operation_training_frame_review(request: HttpRequest, frame_id):
    frame = get_object_or_404(
        OperationTrainingFrame.objects.select_related("operation", "example").prefetch_related("boxes"),
        id=frame_id,
        operation__created_by=request.user,
    )
    try:
        payload = _json_body(request)
        if not isinstance(payload, dict) or set(payload) - {"status", "verified_empty"}:
            raise ValueError("Send status and, only for an empty image, verified_empty.")
        verified_empty = payload.get("verified_empty", False)
        if not isinstance(verified_empty, bool):
            raise ValueError("verified_empty must be true or false.")
        frame = training_frames.review_frame(
            frame=frame,
            user=request.user,
            status=str(payload.get("status") or ""),
            verified_empty=verified_empty,
        )
    except training_frames.TrainingFrameError as error:
        return _error(str(error))
    return _no_store(JsonResponse({"frame": training_frames.serialize_frame(frame)}))


@access()
@require_http_methods(["GET"])
def operation_training_frame_image(request: HttpRequest, frame_id):
    frame = get_object_or_404(
        OperationTrainingFrame.objects.select_related("operation"), id=frame_id, operation__created_by=request.user
    )
    try:
        body = training_frames.image_bytes(frame)
    except training_frames.TrainingFrameError:
        return _error("The stored frame is unavailable or has changed; re-extract it from its source recording.")
    response = HttpResponse(body, content_type="image/png")
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@access(POST="label")
@require_http_methods(["POST"])
def execution_capture_examples(request: HttpRequest, execution_id):
    """Capture diagnosis-linked example candidates from one owned succeeded run."""
    execution = get_object_or_404(
        OperationExecution.objects.select_related("bundle__operation__site", "recording"),
        id=execution_id,
        created_by=request.user,
    )
    try:
        result = learning_examples.capture_from_execution(execution=execution, user=request.user)
    except learning_examples.ExampleError as error:
        return _error(str(error))
    return _no_store(JsonResponse(result.as_dict(), status=201 if result.created else 200))


@access(POST="train")
@require_http_methods(["POST"])
def learning_example_status(request: HttpRequest, example_id):
    """Verify or reject one owned learning example."""
    example = get_object_or_404(
        OperationLearningExample.objects.select_related("operation"),
        id=example_id,
        operation__created_by=request.user,
    )
    try:
        payload = _json_body(request)
        status = str(payload.get("status") or "")
        note = payload.get("note")
        if note is not None:
            note = str(note)
        row = learning_examples.set_example_status(example=example, user=request.user, status=status, note=note)
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not update that example.")
    return _no_store(JsonResponse({"example": learning_examples.serialize_example(row)}))


@access()
@require_http_methods(["GET"])
def operation_review_queue(request: HttpRequest, operation_id):
    """Return bounded, burst-suppressed pending review queue and counts (T34)."""
    operation = _owner_operation(request, operation_id)
    try:
        raw_max = (request.GET.get("max_items") or "").strip()
        max_items = int(raw_max) if raw_max else learning_examples.DEFAULT_QUEUE_MAX_ITEMS
        raw_spacing = (request.GET.get("min_spacing_seconds") or "").strip()
        min_spacing = float(raw_spacing) if raw_spacing else learning_examples.DEFAULT_MIN_SPACING_SECONDS
        include_dense = (request.GET.get("include_dense") or "").strip().lower() in ("1", "true", "yes")
        polarity = (request.GET.get("polarity") or "").strip() or None
        queue = learning_examples.sample_review_queue(
            operation=operation,
            max_items=max_items,
            min_spacing_seconds=min_spacing,
            include_dense=include_dense,
            polarity=polarity,
        )
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not build the review queue.")
    return _no_store(JsonResponse(queue))


@access(POST="train")
@require_http_methods(["POST"])
def operation_review_queue_bulk(request: HttpRequest, operation_id):
    """Verify or reject a batch of learning examples for one owned operation (T34)."""
    operation = _owner_operation(request, operation_id)
    try:
        payload = _json_body(request)
        if not isinstance(payload, dict):
            raise ValueError("Send a JSON object.")
        example_ids = payload.get("example_ids")
        status = str(payload.get("status") or "")
        note = payload.get("note")
        if note is not None:
            note = str(note)
        result = learning_examples.bulk_set_example_status(
            operation=operation,
            user=request.user,
            example_ids=example_ids,
            status=status,
            note=note,
        )
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not update those examples.")
    return _no_store(JsonResponse(result))


@access()
@require_http_methods(["GET"])
def operation_learning_splits(request: HttpRequest, operation_id):
    """Return recording/session-aware train/val/test split manifest for verified examples (T35)."""
    from .datasets.splits import SplitConfig

    operation = _owner_operation(request, operation_id)
    try:
        grouping = (request.GET.get("grouping") or "").strip() or learning_splits.GROUPING_RECORDING
        raw_seed = (request.GET.get("seed") or "").strip()
        config = SplitConfig.from_payload({"seed": int(raw_seed)}) if raw_seed else SplitConfig.default()
        include_items = (request.GET.get("include_items") or "1").strip().lower() not in ("0", "false", "no")
        manifest = learning_splits.build_split_manifest(
            operation=operation,
            grouping=grouping,
            split_config=config,
            include_items=include_items,
        )
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not build dataset splits.")
    return _no_store(JsonResponse(manifest))


@access()
@require_http_methods(["GET"])
def operation_teaching_overview(request: HttpRequest, operation_id):
    """Return compatible starting models and guided teaching job history for one operation (T36)."""
    operation = _owner_operation(request, operation_id)
    return _no_store(JsonResponse(learning_teaching.teaching_overview(operation=operation, user=request.user)))


@access(POST="train")
@require_http_methods(["GET", "POST"])
def operation_teaching_jobs(request: HttpRequest, operation_id):
    """List or start guided teaching jobs for one owned operation (T36)."""
    operation = _owner_operation(request, operation_id)
    if request.method == "GET":
        jobs = (
            OperationTrainingJob.objects.filter(operation=operation)
            .select_related("base_model_version", "base_model_version__project")
            [:20]
        )
        return _no_store(
            JsonResponse(
                {
                    "schema": "t36.teaching_jobs.v1",
                    "jobs": [learning_teaching.serialize_job(j) for j in jobs],
                }
            )
        )

    try:
        payload = _json_body(request)
        if not isinstance(payload, dict):
            raise ValueError("Send a JSON object.")
        raw_model_id = payload.get("base_model_version_id")
        if not raw_model_id:
            raise ValueError("Choose a compatible starting model.")
        try:
            model_uuid = uuid.UUID(str(raw_model_id))
        except (ValueError, TypeError) as error:
            raise ValueError("Provide a valid starting model id.") from error

        base_model = get_object_or_404(
            ModelVersion.objects.select_related("project", "training_run", "training_run__dataset_version"),
            id=model_uuid,
            training_run__created_by=request.user,
        )
        draft = None
        if payload.get("draft_id"):
            try:
                draft_uuid = uuid.UUID(str(payload["draft_id"]))
            except (ValueError, TypeError) as error:
                raise ValueError("Provide a valid operation draft.") from error
            draft = get_object_or_404(
                OperationDraft, id=draft_uuid, operation=operation, created_by=request.user
            )

        grouping = str(payload.get("grouping") or learning_splits.GROUPING_RECORDING)
        preset = str(payload.get("preset") or "quick")
        epochs = payload.get("epochs")
        learning_rate = payload.get("learning_rate")
        job = learning_teaching.start_teaching_job(
            operation=operation,
            user=request.user,
            base_model_version=base_model,
            draft=draft,
            grouping=grouping,
            preset=preset,
            epochs=epochs,
            learning_rate=learning_rate,
        )
    except learning_teaching.TeachingError as error:
        return _error(str(error), status=error.status)
    except (TypeError, ValueError) as error:
        return _error(str(error) or "Could not start guided teaching.")
    return _no_store(JsonResponse({"job": learning_teaching.serialize_job(job)}, status=201))


def _owner_teaching_job(request: HttpRequest, job_id) -> OperationTrainingJob:
    return get_object_or_404(
        OperationTrainingJob.objects.select_related(
            "operation",
            "base_model_version",
            "base_model_version__project",
            "base_model_version__training_run",
            "base_model_version__training_run__dataset_version",
            "draft",
        ),
        id=job_id,
        operation__created_by=request.user,
    )


@access()
@require_http_methods(["GET"])
def operation_teaching_job_detail(request: HttpRequest, job_id):
    """Return status, progress, and exact lineage for one guided teaching job (T36)."""
    job = _owner_teaching_job(request, job_id)
    return _no_store(JsonResponse({"job": learning_teaching.serialize_job(job)}))


@access(POST="train")
@require_http_methods(["POST"])
def operation_teaching_job_cancel(request: HttpRequest, job_id):
    """Cancel a queued or running guided teaching job cleanly (T36)."""
    job = _owner_teaching_job(request, job_id)
    try:
        updated = learning_teaching.cancel_teaching_job(job=job, user=request.user)
    except learning_teaching.TeachingError as error:
        return _error(str(error), status=error.status)
    return _no_store(JsonResponse({"job": learning_teaching.serialize_job(updated)}))


@access(POST="train")
@require_http_methods(["POST"])
def operation_teaching_job_retry(request: HttpRequest, job_id):
    """Retry a failed or cancelled guided teaching job preserving lineage (T36)."""
    job = _owner_teaching_job(request, job_id)
    try:
        retried = learning_teaching.retry_teaching_job(job=job, user=request.user)
    except learning_teaching.TeachingError as error:
        return _error(str(error), status=error.status)
    return _no_store(JsonResponse({"job": learning_teaching.serialize_job(retried)}, status=201))
