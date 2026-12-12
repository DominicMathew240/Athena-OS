"""Authenticated CRUD for planning-only detector discovery drafts."""
import json

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.views.decorators.http import require_http_methods

from .permissions import LABEL, VIEW, access
from . import mqtt_tls_connector
from . import simulation as discovery_simulation
from .detector_discovery import PACKS, validate_discovery_payload
from .forms import ProjectCreateForm, default_recipe_for
from .models import DetectorSpecificationDraft, DetectorSpecificationRevision, Project


def _error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def _body(request):
    if len(request.body) > 70_000:
        raise ValueError("Request exceeds the 70 KB limit.")
    try:
        value = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Request body must be valid JSON.") from None
    if not isinstance(value, dict):
        raise ValueError("Request body must be a JSON object.")
    return value


def _serialize(draft):
    return {"id": str(draft.pk), "payload": draft.payload, "project_details": draft.project_details,
            "project_id": str(draft.project_id) if draft.project_id else None,
            "revision": draft.revision, "status": draft.status, "updated_at": draft.updated_at.isoformat()}


@access()
@require_http_methods(["GET"])
def detector_discovery_page(request):
    return TemplateResponse(request, "projects/detector_discovery.html", {"nav": "discover"})


@access(GET=VIEW, POST=LABEL)
@require_http_methods(["GET", "POST"])
def detector_discovery_drafts(request):
    if request.method == "GET":
        return JsonResponse({"drafts": [_serialize(d) for d in DetectorSpecificationDraft.objects.filter(created_by=request.user)]})
    try:
        data = _body(request)
        payload = validate_discovery_payload(data.get("payload", {}), final=False)
        project_details = data.get("project", {})
        if not isinstance(project_details, dict):
            raise ValueError("Project details must be a JSON object.")
    except ValueError as exc:
        return _error(str(exc))
    draft = DetectorSpecificationDraft.objects.create(
        created_by=request.user, payload=payload, project_details=project_details
    )
    return JsonResponse({"draft": _serialize(draft)}, status=201)


@access(GET=VIEW, POST=LABEL)
@require_http_methods(["GET", "POST"])
def detector_discovery_draft(request, draft_id):
    draft = get_object_or_404(DetectorSpecificationDraft, pk=draft_id, created_by=request.user)
    if request.method == "GET":
        return JsonResponse({"draft": _serialize(draft), "revisions": [
            {"number": rev.number, "created_at": rev.created_at.isoformat(), "payload": rev.payload}
            for rev in draft.confirmed_revisions.all()
        ]})
    try:
        data = _body(request)
        expected = data.get("revision")
        action = data.get("action", "save")
        if not isinstance(expected, int) or isinstance(expected, bool):
            return _error("A numeric draft revision is required.")
        if action not in {"save", "finalize", "revise"}:
            return _error("Action must be save, finalize, or revise.")
    except ValueError as exc:
        return _error(str(exc))

    if action == "revise":
        from copy import deepcopy

        with transaction.atomic():
            locked = DetectorSpecificationDraft.objects.select_for_update().filter(
                pk=draft.pk, created_by=request.user
            ).first()
            if locked is None:
                return _error("Draft not found.", 404)
            if locked.revision != expected:
                return _error("Draft changed; reload before revising.", 409)
            if locked.status != DetectorSpecificationDraft.FINALIZED:
                return _error("Only a finalized specification can be revised into a new draft.", 409)
            next_payload = deepcopy(locked.payload if isinstance(locked.payload, dict) else {})
            next_payload["review"] = {"confirmed_by_user": False}
            ext = dict(next_payload.get("extensions") or {})
            ext["revised_from_draft_id"] = str(locked.pk)
            ext["revised_from_revision"] = locked.revision
            next_payload["extensions"] = ext
            next_payload = validate_discovery_payload(next_payload, final=False)
            new_draft = DetectorSpecificationDraft.objects.create(
                created_by=request.user,
                payload=next_payload,
                project_details=deepcopy(locked.project_details if isinstance(locked.project_details, dict) else {}),
            )
        return JsonResponse({
            "draft": _serialize(new_draft),
            "revised_from": {
                "draft_id": str(locked.pk),
                "revision": locked.revision,
                "project_id": str(locked.project_id) if locked.project_id else None,
            },
        }, status=201)

    try:
        payload = validate_discovery_payload(data.get("payload", {}), final=(action == "finalize"))
        project_details = data.get("project", draft.project_details)
        if not isinstance(project_details, dict):
            raise ValueError("Project details must be a JSON object.")
    except ValueError as exc:
        return _error(str(exc))

    project_form = None
    if action == "finalize" and ("project" in data or draft.project_details):
        project_form = ProjectCreateForm(project_details)
        if not project_form.is_valid():
            field, errors = next(iter(project_form.errors.items()))
            return _error(f"{field}: {errors[0]}")

    try:
        with transaction.atomic():
            locked = DetectorSpecificationDraft.objects.select_for_update().filter(
                pk=draft.pk, created_by=request.user
            ).first()
            if locked is None:
                return _error("Draft not found.", 404)
            if locked.revision != expected:
                return _error("Draft changed; reload before saving.", 409)
            if locked.status != DetectorSpecificationDraft.EDITING:
                return _error("Finalized drafts are read-only.", 409)

            project = None
            if project_form is not None:
                project_data = project_form.cleaned_data.copy()
                recipe_key = project_data.pop("recipe") or default_recipe_for(project_data["modality"])
                project = Project.objects.create(recipe=recipe_key or None, **project_data)

            locked.payload = payload
            locked.project_details = project_details
            locked.revision += 1
            if action == "finalize":
                locked.status = DetectorSpecificationDraft.FINALIZED
                locked.project = project
                DetectorSpecificationRevision.objects.create(
                    draft=locked, project=project, number=locked.revision, created_by=request.user,
                    payload=payload, schema_version=payload["schema_version"],
                )
            locked.save(update_fields=("payload", "project_details", "revision", "status", "project", "updated_at"))
    except Exception:
        # The transaction rolls back all three writes; do not expose DB details to clients.
        if project_form is not None:
            return _error("Could not create the project. No changes were saved.", 500)
        raise

    result = {"draft": _serialize(locked),
              "finalized_revision": locked.revision if action == "finalize" else None}
    if project is not None:
        result["project"] = {"id": str(project.pk), "name": project.name, "modality": project.modality, "recipe": project.recipe}
    return JsonResponse(result, status=201 if project is not None else 200)


@access()
@require_http_methods(["GET"])
def detector_discovery_catalog(request):
    # Catalog status is suggestion-only; capability truth is not accepted from clients.
    return JsonResponse({"schema_version": "1.0", "packs": PACKS,
                         "capability_statuses": ["available", "needs_configuration", "planned", "unsupported", "unknown"],
                         "notice": "Suggestions are planning aids; they do not establish device, connector, or action support."})

@access()
@require_http_methods(["GET"])
def detector_discovery_simulation(request):
    """Return a bounded simulated scenario for the discovery demo surface.

    Always provenance=simulated. Does not connect equipment or write readings.
    """
    scenario_id = (request.GET.get("scenario") or "plant_room_pump").strip()
    state = (request.GET.get("state") or "normal").strip()
    seed = (request.GET.get("seed") or "demo").strip()[:64] or "demo"
    if request.GET.get("list") in {"1", "true", "yes"}:
        return JsonResponse({
            "provenance": "simulated",
            "scenario_version": discovery_simulation.SIMULATION_SCENARIO_VERSION,
            "scenarios": discovery_simulation.list_scenarios(),
        })
    payload = discovery_simulation.build_simulation_payload(scenario_id, state=state, seed=seed)
    if payload is None:
        return JsonResponse({
            "error": "unknown_scenario_or_state",
            "provenance": "simulated",
            "scenarios": discovery_simulation.list_scenarios(),
        }, status=404)
    return JsonResponse(payload)


@access(POST=LABEL)
@require_http_methods(["GET", "POST"])
def mqtt_tls_connector_stub(request):
    """MQTT over TLS planning stub: describe or refuse connect; never stores secrets."""
    if request.method == "GET":
        return JsonResponse(mqtt_tls_connector.describe())
    try:
        body = _body(request)
    except ValueError as exc:
        return _error(str(exc))
    # Never pass secrets into storage paths — attempt_connect only inspects keys.
    result = mqtt_tls_connector.attempt_connect(body if isinstance(body, dict) else {})
    status = 400 if result.get("error") == "credentials_not_accepted" else 501
    return JsonResponse(result, status=status)

