"""API endpoints for P1 (F01–F05), P2 (G01–G05), and Research (G06–G07)."""

from __future__ import annotations

import json
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from . import (
    mixed_and_import,
    multimodal_experiment,
    multimodal_runtime,
    platform_governance,
    sensors_and_signals,
)
from .api_common import no_store
from .models import Project, SensorFeed
from .permissions import ADMIN, LABEL, TRAIN, VIEW, access
from .training.lifecycle import LifecycleError


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise LifecycleError("Request body must be valid JSON.", 400) from None
    if not isinstance(data, dict):
        raise LifecycleError("Request body must be a JSON object.", 400)
    return data


def _err(exc: LifecycleError) -> JsonResponse:
    return no_store(JsonResponse({"error": exc.message, **exc.extra}, status=exc.status))


# -- F01: Audio waveform, recording splits, and new-clip runtime -----------------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_audio_splits(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    try:
        body = _json_body(request)
        res = multimodal_runtime.audio_recording_splits(project, seed=int(body.get("seed", 42)))
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_audio_predict(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    f = request.FILES.get("clip") or request.FILES.get("file")
    if f is None:
        return no_store(JsonResponse({"error": "Upload a WAV file in 'clip'."}, status=400))
    try:
        res = multimodal_runtime.predict_audio_clip(project, request.user, f.read())
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- F02: Text CSV mapping preview/import and single-message runtime -------------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_text_mapping(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    try:
        if request.FILES.get("file"):
            raw = request.FILES["file"].read()
            filename = request.FILES["file"].name
            text_col = request.POST.get("text_column") or None
            label_col = request.POST.get("label_column") or None
            group_col = request.POST.get("group_column") or None
            commit = str(request.POST.get("commit", "false")).lower() in ("1", "true", "yes")
        else:
            body = _json_body(request)
            raw = str(body.get("csv_text") or "").encode("utf-8")
            filename = str(body.get("filename") or "messages.csv")
            text_col = body.get("text_column")
            label_col = body.get("label_column")
            group_col = body.get("group_column")
            commit = bool(body.get("commit", False))

        if commit:
            res = multimodal_runtime.import_mapped_text_csv(
                project, request.user, raw, text_column=text_col, label_column=label_col, group_column=group_col, filename=filename
            )
            return no_store(JsonResponse(res, status=201))
        res = multimodal_runtime.preview_text_csv_mapping(
            raw, text_column=text_col, label_column=label_col, group_column=group_col
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_text_predict(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    try:
        body = _json_body(request)
        res = multimodal_runtime.predict_text_message(project, request.user, body.get("text", ""))
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- F03: Tabular schema preview (with leakage warnings) and single-row runtime --------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_tabular_preview(request: HttpRequest, project_id) -> JsonResponse:
    get_object_or_404(Project, pk=project_id)
    try:
        if request.FILES.get("file"):
            raw = request.FILES["file"].read()
            filename = request.FILES["file"].name
            target = request.POST.get("target_column") or None
        else:
            body = _json_body(request)
            raw = str(body.get("csv_text") or "").encode("utf-8")
            filename = str(body.get("filename") or "data.csv")
            target = body.get("target_column")
        res = multimodal_runtime.preview_tabular_schema(raw, filename=filename, target_column=target)
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_tabular_predict(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    try:
        body = _json_body(request)
        res = multimodal_runtime.predict_tabular_row(project, request.user, body.get("row", {}))
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- F04: Mixed-input pairing (Photo + Spreadsheet by explicit case_id) ----------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def api_mixed_case_evaluate(request: HttpRequest) -> JsonResponse:
    try:
        body = _json_body(request)
        res = mixed_and_import.evaluate_mixed_input_case(
            case_id=str(body.get("case_id") or ""),
            photo_step=body.get("photo_step"),
            spreadsheet_rows=body.get("spreadsheet_rows") or [],
            pairing_confirmed=bool(body.get("pairing_confirmed", False)),
            max_row_age_seconds=int(body.get("max_row_age_seconds", 3600)),
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- F05: Dataset reuse ("Use my labelled data") & fixtures ----------------------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def project_labelled_import(request: HttpRequest, project_id) -> JsonResponse:
    project = get_object_or_404(Project, pk=project_id)
    try:
        body = _json_body(request)
        action = str(body.get("action") or "preview").strip().lower()
        if action == "rollback":
            res = mixed_and_import.rollback_labelled_import(
                project, request.user, import_batch_id=str(body.get("import_batch_id") or "")
            )
            return no_store(JsonResponse(res))
        if action == "commit":
            res = mixed_and_import.commit_labelled_import(
                project, request.user, fmt=body.get("format", ""), payload=body.get("payload"), class_names=body.get("class_names")
            )
            return no_store(JsonResponse(res, status=201))
        res = mixed_and_import.preview_labelled_import(
            project, fmt=body.get("format", ""), payload=body.get("payload"), class_names=body.get("class_names")
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


@access(GET=VIEW)
@require_http_methods(["GET"])
def api_task_fixtures(request: HttpRequest, recipe_key: str) -> JsonResponse:
    try:
        res = mixed_and_import.task_sample_and_broken_fixtures(recipe_key)
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- G01 & G02: Real sensor feeds, HTTPS push ingest, and signal windowing -------------------


@access(GET=VIEW, POST=TRAIN)
@require_http_methods(["GET", "POST"])
def api_sensor_feeds(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        feeds = list(SensorFeed.objects.all()[:100])
        if not feeds:
            return no_store(JsonResponse({"feeds": [], "health": sensors_and_signals.feed_health_status(None)}))
        return no_store(
            JsonResponse(
                {
                    "feeds": [
                        {
                            "id": str(f.id),
                            "name": f.name,
                            "source_id": f.source_id,
                            "protocol": f.protocol,
                            "expected_unit": f.expected_unit,
                            "retention_days": f.retention_days,
                            "health": sensors_and_signals.feed_health_status(f),
                        }
                        for f in feeds
                    ]
                }
            )
        )
    try:
        body = _json_body(request)
        feed, token = sensors_and_signals.create_sensor_feed(
            request.user,
            name=body.get("name", ""),
            source_id=body.get("source_id", ""),
            protocol=body.get("protocol", SensorFeed.PROTO_HTTPS_PUSH),
            expected_unit=body.get("expected_unit", "unit"),
            freshness_seconds=int(body.get("freshness_seconds", 300)),
            retention_days=int(body.get("retention_days", 30)),
            endpoint_url=body.get("endpoint_url", ""),
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(
        JsonResponse(
            {
                "feed": {"id": str(feed.id), "source_id": feed.source_id, "protocol": feed.protocol},
                "one_time_token": token,
                "notice": "Save this token now; only its SHA-256 digest is stored on the server.",
            },
            status=201,
        )
    )


@access(POST=LABEL)
@require_http_methods(["POST"])
def api_sensor_ingest(request: HttpRequest) -> JsonResponse:
    try:
        body = _json_body(request)
        auth = request.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else str(body.get("token") or "")
        res = sensors_and_signals.ingest_https_push(
            str(body.get("source_id") or ""),
            bearer_token=token,
            event_id=str(body.get("event_id") or ""),
            value=body.get("value"),
            unit=str(body.get("unit") or ""),
            recorded_at=body.get("recorded_at"),
            metadata=body.get("metadata"),
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res, status=201 if res["created"] else 200))


@access(POST=LABEL)
@require_http_methods(["POST"])
def api_signal_windows(request: HttpRequest) -> JsonResponse:
    try:
        body = _json_body(request)
        res = sensors_and_signals.build_signal_windows(
            body.get("readings") or [],
            source_id=str(body.get("source_id") or "sensor"),
            window_size=int(body.get("window_size", 4)),
            step_size=int(body.get("step_size", 2)),
            max_gap_seconds=float(body.get("max_gap_seconds", 60.0)),
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


# -- G03–G05 & G06–G07: Governance, Audit Export, and Joint Experiment -----------------------


@access(GET=ADMIN)
@require_http_methods(["GET"])
def api_audit_export(request: HttpRequest) -> JsonResponse:
    try:
        res = platform_governance.build_audit_export(request.user)
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))


@access(POST=TRAIN)
@require_http_methods(["POST"])
def api_joint_experiment(request: HttpRequest) -> JsonResponse:
    try:
        body = _json_body(request)
        res = multimodal_experiment.run_joint_vs_composed_experiment(
            body.get("examples") or [],
            min_joint_gain=float(body.get("min_joint_gain", 0.03)),
        )
    except LifecycleError as exc:
        return _err(exc)
    return no_store(JsonResponse(res))
