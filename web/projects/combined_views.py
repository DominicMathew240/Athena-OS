"""Views for server-derived capabilities, combined two-tool workflows, case runs, and human review queue."""

from __future__ import annotations

import json
from typing import Any

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.http import FileResponse, HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.views.decorators.http import require_http_methods

from . import capabilities, combined_decision, combined_service, permissions
from .api_common import no_store
from .models import CaseRun, CombinedWorkflow, InferenceApp, Project, WorkflowVersion
from .permissions import APPROVE, LABEL, TRAIN, VIEW, access
from .training.lifecycle import LifecycleError


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if len(request.body) > 100_000:
        raise LifecycleError("Request body exceeds the 100 KB limit.", 400)
    if not request.body:
        return {}
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise LifecycleError("Request body must be valid JSON.", 400) from None
    if not isinstance(data, dict):
        raise LifecycleError("Request body must be a JSON object.", 400)
    return data


def _error_response(exc: LifecycleError) -> JsonResponse:
    return no_store(JsonResponse({"error": exc.message, **exc.extra}, status=exc.status))


# -- A02: Server-derived capabilities --------------------------------------------------------


@access()
@require_http_methods(["GET"])
def api_capabilities(request: HttpRequest) -> JsonResponse:
    return no_store(JsonResponse(capabilities.build_capabilities_payload(request.user)))


# -- B06: Labelled sample project ------------------------------------------------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def api_create_sample_package(request: HttpRequest) -> JsonResponse:
    try:
        result = combined_service.create_sample_package_project(request.user)
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result, status=201))


# -- C01, C02, C03, C06, C07, D03: Combined Workflow API -------------------------------------


@access(GET=VIEW, POST=LABEL)
@require_http_methods(["GET", "POST"])
def workflow_collection(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        items = []
        for wf in CombinedWorkflow.objects.select_related("active_version").all()[:100]:
            try:
                combined_service.require_workflow_permission(request.user, wf, VIEW)
            except LifecycleError:
                continue
            items.append(combined_service.serialize_workflow(wf))
        # Also return reusable approved photo apps the user can view for slot selection
        approved_apps = []
        for app in InferenceApp.objects.select_related("project", "model_version").filter(
            status=InferenceApp.ACTIVE,
            project__modality="image",
        ):
            if app.config.get("output", "boxes") != "boxes":
                continue
            if app.model_version.stage != app.model_version.APPROVED:
                continue
            if not permissions.can(request.user, VIEW, app.project):
                continue
            approved_apps.append(
                {
                    "id": str(app.id),
                    "name": app.name,
                    "slug": app.slug,
                    "project_id": str(app.project_id),
                    "project_name": app.project.name,
                    "model_version": app.model_version.version,
                    "labels": list(app.config.get("displayed_labels") or app.model_version.label_names),
                }
            )
        return no_store(JsonResponse({"workflows": items, "reusable_photo_apps": approved_apps}))

    try:
        body = _json_body(request)
        wf = combined_service.create_workflow_draft(
            request.user,
            name=body.get("name", "Check a package"),
            slug=body.get("slug"),
            template_key=body.get("template_key", "check-a-package"),
            slots=body.get("slots"),
            rule_config=body.get("rule_config"),
            layout_config=body.get("layout_config"),
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"workflow": combined_service.serialize_workflow(wf)}, status=201))


@access(GET=VIEW, PATCH=TRAIN, POST=TRAIN)
@require_http_methods(["GET", "PATCH", "POST"])
def workflow_detail(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    if request.method == "GET":
        try:
            combined_service.require_workflow_permission(request.user, wf, VIEW)
        except LifecycleError as exc:
            return _error_response(exc)
        versions = [combined_service.serialize_version(v) for v in wf.versions.all()[:20]]
        events = [
            {
                "id": str(e.id),
                "kind": e.kind,
                "note": e.note,
                "version_id": str(e.workflow_version_id) if e.workflow_version_id else None,
                "actor": f"u{e.actor_id_snapshot}" if e.actor_id_snapshot else None,
                "created_at": e.created_at.isoformat(),
            }
            for e in wf.events.all()
        ]
        return no_store(
            JsonResponse(
                {
                    "workflow": combined_service.serialize_workflow(wf),
                    "versions": versions,
                    "events": events,
                }
            )
        )

    try:
        body = _json_body(request)
        expected = body.get("revision")
        if not isinstance(expected, int) or isinstance(expected, bool):
            raise LifecycleError("A numeric workflow revision is required when saving.", 400)
        wf = combined_service.update_workflow_draft(
            wf,
            request.user,
            expected_revision=expected,
            name=body.get("name"),
            slots=body.get("slots"),
            rule_config=body.get("rule_config"),
            layout_config=body.get("layout_config"),
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"workflow": combined_service.serialize_workflow(wf)}))


@access(GET=VIEW)
@require_http_methods(["GET"])
def workflow_preview(request: HttpRequest, workflow_id) -> JsonResponse:
    """C05 + C06: Server-side preview matching the operator check screen using the shared decision rule."""
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    try:
        combined_service.require_workflow_permission(request.user, wf, VIEW)
    except LifecycleError as exc:
        return _error_response(exc)

    slots = wf.slots or combined_service.default_package_slots()
    s0 = slots[0] if len(slots) > 0 else {"slot_key": "damage", "title": "Find damage", "check_kind": "presence_concern"}
    s1 = slots[1] if len(slots) > 1 else {"slot_key": "label", "title": "Check for a label", "check_kind": "absence_concern"}

    def _ev(slot, outcome, code, text):
        return combined_decision.StepEvaluation(
            slot_key=slot["slot_key"],
            title=slot["title"],
            check_kind=slot.get("check_kind", "presence_concern"),
            status="succeeded" if outcome != "unknown" else "failed",
            outcome=outcome,
            reason_code=code,
            reason_text=text,
            matched_labels=("dent",) if (outcome == "concern" and slot.get("check_kind") == "presence_concern") else (),
            detection_count=1 if outcome == "concern" else 0,
        )

    examples = {
        "clear": combined_decision.combine_outcomes(
            _ev(s0, "clear", "no_damage_flagged", "No damage flagged."),
            _ev(s1, "clear", "label_visible", "The label is visible."),
        ),
        "mixed_damage": combined_decision.combine_outcomes(
            _ev(s0, "concern", "damage_flagged", "Damage check found a dent."),
            _ev(s1, "clear", "label_visible", "The label is visible."),
        ),
        "mixed_missing_label": combined_decision.combine_outcomes(
            _ev(s0, "clear", "no_damage_flagged", "No damage flagged."),
            _ev(s1, "concern", "possible_missing_label", "Possible missing label in a confirmed view."),
        ),
        "two_concerns": combined_decision.combine_outcomes(
            _ev(s0, "concern", "damage_flagged", "Damage check found a dent."),
            _ev(s1, "concern", "possible_missing_label", "Possible missing label in a confirmed view."),
        ),
        "incomplete": combined_decision.combine_outcomes(
            _ev(s0, "clear", "no_damage_flagged", "No damage flagged."),
            _ev(s1, "unknown", "step_failed", "Check for a label could not finish."),
        ),
    }
    return no_store(
        JsonResponse(
            {
                "workflow": combined_service.serialize_workflow(wf),
                "layout": wf.layout_config or combined_service.default_layout_config(wf.name),
                "examples": examples,
            }
        )
    )


@access(POST=TRAIN)
@require_http_methods(["POST"])
def workflow_freeze_version(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    try:
        version = combined_service.freeze_workflow_version(wf, request.user)
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"version": combined_service.serialize_version(version)}, status=201))


@access(POST=APPROVE)
@require_http_methods(["POST"])
def workflow_activate_version(request: HttpRequest, workflow_id, version_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    version = get_object_or_404(WorkflowVersion, pk=version_id, workflow=wf)
    try:
        body = _json_body(request)
        wf = combined_service.activate_workflow_version(wf, version, request.user, note=body.get("note", ""))
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"workflow": combined_service.serialize_workflow(wf)}))


@access(POST=APPROVE)
@require_http_methods(["POST"])
def workflow_rollback_version(request: HttpRequest, workflow_id, version_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    version = get_object_or_404(WorkflowVersion, pk=version_id, workflow=wf)
    try:
        body = _json_body(request)
        wf = combined_service.rollback_workflow_version(wf, version, request.user, note=body.get("note", ""))
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"workflow": combined_service.serialize_workflow(wf)}))


# -- B01, B03, B04: Shared Batch, Coordinated Splits, Combined Teach -------------------------


@access(POST=LABEL)
@require_http_methods(["POST"])
def workflow_shared_batch(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    files = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not files:
        return no_store(JsonResponse({"error": "Attach one or more photos in 'files'."}, status=400))
    source = request.POST.get("source", "upload")
    permission_to_use = str(request.POST.get("permission_to_use", "true")).lower() in ("1", "true", "yes")
    capture_groups = {}
    if request.POST.get("capture_groups"):
        try:
            capture_groups = json.loads(request.POST["capture_groups"])
        except json.JSONDecodeError:
            return no_store(JsonResponse({"error": "capture_groups must be valid JSON."}, status=400))
    try:
        result = combined_service.import_shared_photo_batch(
            wf,
            request.user,
            files,
            source=source,
            permission_to_use=permission_to_use,
            capture_groups=capture_groups,
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result, status=201))


@access(POST=LABEL)
@require_http_methods(["POST"])
def workflow_coordinated_splits(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    try:
        body = _json_body(request)
        seed = int(body.get("seed", 42))
        result = combined_service.compute_coordinated_splits(wf, request.user, seed=seed)
    except (TypeError, ValueError):
        return no_store(JsonResponse({"error": "seed must be an integer."}, status=400))
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result))


@access(POST=TRAIN)
@require_http_methods(["POST"])
def workflow_teach(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    try:
        body = _json_body(request)
        result = combined_service.orchestrate_combined_teach(
            wf,
            request.user,
            backend_name=body.get("backend"),
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result))


@access(GET=VIEW)
@require_http_methods(["GET"])
def workflow_results(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    try:
        result = combined_service.workflow_slot_results(wf, request.user)
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result))


# -- C04, C05, C07, D01, D02: Combined Cases & Human Review ----------------------------------


@access(GET=VIEW, POST=LABEL)
@require_http_methods(["GET", "POST"])
def workflow_cases(request: HttpRequest, workflow_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    if request.method == "GET":
        try:
            combined_service.require_workflow_permission(request.user, wf, VIEW)
        except LifecycleError as exc:
            return _error_response(exc)
        cases = [combined_service.serialize_case(c, include_history=False) for c in wf.cases.all()[:50]]
        return no_store(JsonResponse({"cases": cases}))

    uploaded = request.FILES.get("image") or request.FILES.get("file")
    version_id = request.POST.get("version_id")
    version = None
    if version_id:
        version = get_object_or_404(WorkflowVersion, pk=version_id, workflow=wf)
    idempotency_key = request.headers.get("Idempotency-Key") or request.POST.get("idempotency_key", "")
    view_confirmed = str(request.POST.get("view_confirmed", "true")).lower() in ("1", "true", "yes")
    is_test_run = str(request.POST.get("is_test_run", "false")).lower() in ("1", "true", "yes")
    run_sync = str(request.POST.get("run_sync", "false")).lower() in ("1", "true", "yes")

    try:
        case, created = combined_service.submit_case_run(
            wf,
            request.user,
            uploaded,
            version=version,
            idempotency_key=idempotency_key,
            view_confirmed=view_confirmed,
            is_test_run=is_test_run,
            run_sync=run_sync,
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(
        JsonResponse({"case": combined_service.serialize_case(case), "created": created}, status=201 if created else 200)
    )


@access(GET=VIEW)
@require_http_methods(["GET"])
def workflow_case_detail(request: HttpRequest, workflow_id, case_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    case = get_object_or_404(CaseRun, pk=case_id, workflow=wf)
    try:
        combined_service.require_workflow_permission(request.user, wf, VIEW, version=case.workflow_version)
    except LifecycleError as exc:
        return _error_response(exc)
    if case.status == CaseRun.CHECKING:
        case = combined_service.recompute_case_run(case)
    return no_store(JsonResponse({"case": combined_service.serialize_case(case)}))


@access(GET=VIEW)
@require_http_methods(["GET"])
def workflow_case_image(request: HttpRequest, workflow_id, case_id):
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    case = get_object_or_404(CaseRun, pk=case_id, workflow=wf)
    try:
        combined_service.require_workflow_permission(request.user, wf, VIEW, version=case.workflow_version)
    except LifecycleError as exc:
        return _error_response(exc)
    if not case.image_key or not default_storage.exists(case.image_key):
        return no_store(JsonResponse({"error": "No image stored for this case."}, status=404))
    resp = FileResponse(default_storage.open(case.image_key, "rb"), content_type=case.content_type or "image/png")
    resp["Cache-Control"] = "no-store"
    return resp


@access(POST=LABEL)
@require_http_methods(["POST"])
def workflow_case_retry(request: HttpRequest, workflow_id, case_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    case = get_object_or_404(CaseRun, pk=case_id, workflow=wf)
    try:
        body = _json_body(request)
        slot_key = str(body.get("slot_key") or "").strip()
        if not slot_key:
            raise LifecycleError("slot_key is required.", 400)
        case = combined_service.retry_failed_step(case, slot_key, request.user)
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"case": combined_service.serialize_case(case)}))


@access(POST=LABEL)
@require_http_methods(["POST"])
def workflow_case_review(request: HttpRequest, workflow_id, case_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    case = get_object_or_404(CaseRun, pk=case_id, workflow=wf)
    try:
        body = _json_body(request)
        expected = body.get("review_revision")
        if not isinstance(expected, int) or isinstance(expected, bool):
            raise LifecycleError("A numeric review_revision is required.", 400)
        reassign_user = None
        if body.get("reassign_to_user_id"):
            User = get_user_model()
            reassign_user = User.objects.filter(pk=body["reassign_to_user_id"]).first()
        case = combined_service.review_case_action(
            case,
            request.user,
            action=str(body.get("action") or ""),
            expected_revision=expected,
            outcome=str(body.get("outcome") or ""),
            note=body.get("note", ""),
            reassign_to_user=reassign_user,
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse({"case": combined_service.serialize_case(case)}))


@access(POST=LABEL)
@require_http_methods(["POST"])
def workflow_case_feedback(request: HttpRequest, workflow_id, case_id) -> JsonResponse:
    wf = get_object_or_404(CombinedWorkflow, pk=workflow_id)
    case = get_object_or_404(CaseRun, pk=case_id, workflow=wf)
    try:
        body = _json_body(request)
        result = combined_service.record_case_tool_feedback(
            case,
            request.user,
            slot_key=str(body.get("slot_key") or ""),
            verdict=str(body.get("verdict") or ""),
            prediction_index=body.get("prediction_index"),
            label=str(body.get("label") or ""),
            box=body.get("box"),
            note=body.get("note", ""),
            send_to_project=bool(body.get("send_to_project", True)),
        )
    except LifecycleError as exc:
        return _error_response(exc)
    return no_store(JsonResponse(result, status=201))


@access(GET=VIEW)
@require_http_methods(["GET"])
def review_queue_list(request: HttpRequest) -> JsonResponse:
    """D01: List queued, claimed, retake-requested, or resolved cases the user is allowed to view."""
    status_filter = (request.GET.get("status") or "open").strip()
    qs = CaseRun.objects.select_related("workflow", "workflow_version", "claimed_by").all()
    if status_filter == "open":
        qs = qs.filter(review_status__in=(CaseRun.REVIEW_PENDING, CaseRun.REVIEW_CLAIMED))
    elif status_filter in (
        CaseRun.REVIEW_PENDING,
        CaseRun.REVIEW_CLAIMED,
        CaseRun.REVIEW_RESOLVED,
        CaseRun.REVIEW_RETAKE,
    ):
        qs = qs.filter(review_status=status_filter)
    else:
        qs = qs.exclude(review_status=CaseRun.REVIEW_NOT_REQUIRED)

    items = []
    for case in qs[:100]:
        try:
            combined_service.require_workflow_permission(request.user, case.workflow, VIEW, version=case.workflow_version)
        except LifecycleError:
            continue
        items.append(combined_service.serialize_case(case, include_history=True))

    counts = {
        "pending": CaseRun.objects.filter(review_status=CaseRun.REVIEW_PENDING).count(),
        "claimed": CaseRun.objects.filter(review_status=CaseRun.REVIEW_CLAIMED).count(),
        "retake_requested": CaseRun.objects.filter(review_status=CaseRun.REVIEW_RETAKE).count(),
        "resolved": CaseRun.objects.filter(review_status=CaseRun.REVIEW_RESOLVED).count(),
    }
    return no_store(JsonResponse({"cases": items, "counts": counts}))


# -- HTML Pages (A04, A05, C06, C07, D01) ----------------------------------------------------


@access()
@require_http_methods(["GET"])
def workflow_builder_page(request: HttpRequest):
    return TemplateResponse(request, "projects/workflow_builder.html", {"nav": "discover"})


@access()
@require_http_methods(["GET"])
def workflow_operator_page(request: HttpRequest, slug: str):
    wf = get_object_or_404(CombinedWorkflow, slug=slug)
    try:
        combined_service.require_workflow_permission(request.user, wf, VIEW, version=wf.active_version)
    except LifecycleError as exc:
        return permissions.denied(request, VIEW, message=exc.message)
    return TemplateResponse(
        request,
        "projects/workflow_checkscreen.html",
        {"nav": "detectors", "workflow": wf, "workflow_json": json.dumps(combined_service.serialize_workflow(wf))},
    )


@access()
@require_http_methods(["GET"])
def review_queue_page(request: HttpRequest):
    return TemplateResponse(request, "projects/review_queue.html", {"nav": "review_queue"})
