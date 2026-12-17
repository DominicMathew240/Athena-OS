"""Combined two-tool workflow service (Master Tasks B01–B06, C01–C07, D01–D03).

Keeps the existing single-tool Django architecture, project permissions, frozen datasets,
approved model versions, and append-only evidence intact while coordinating two photo
checks into one case decision and human review queue.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
from datetime import timedelta
from typing import Any

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, ImageDraw

from . import combined_decision, feedback_import, permissions
from .datasets import service as dataset_service
from .forms import ProjectCreateForm
from .inference import runner as inference_runner, schema as inference_schema, service as inference_service
from .models import (
    Asset,
    BoxAnnotation,
    CaseReview,
    CaseRun,
    CaseStep,
    CombinedWorkflow,
    FeedbackRecord,
    InferenceApp,
    ModelVersion,
    ObservationRecord,
    Project,
    SharedPhotoBatch,
    TrainingRun,
    WorkflowEvent,
    WorkflowVersion,
)
from .training import lifecycle as training_lifecycle, training_settings
from .training.lifecycle import LifecycleError

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$")
SLOT_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

MAX_STEP_RETRIES = 2
ALLOWED_SLOT_KEYS = frozenset(
    {
        "slot_key",
        "title",
        "mode",
        "check_kind",
        "project_id",
        "app_id",
        "new_project",
        "worked_example",
        "absence_rule_validated",
    }
)
ALLOWED_RULE_KEYS = frozenset({"rule_key", "require_confirmed_view"})
ALLOWED_LAYOUT_CARDS = ("photo", "first_check", "second_check", "result", "review_controls")
REQUIRED_LAYOUT_CARDS = frozenset({"photo", "first_check", "second_check", "result", "review_controls"})
ALLOWED_LAYOUT_KEYS = frozenset({"title", "card_order", "show_overlay_toggles", "show_help_copy"})


def default_package_slots() -> list[dict[str, Any]]:
    return [
        {
            "slot_key": "damage",
            "title": "Find damage",
            "mode": "new",
            "check_kind": combined_decision.CHECK_PRESENCE_CONCERN,
            "project_id": None,
            "app_id": None,
            "worked_example": {
                "prompt": "Where is the damage?",
                "negative_label": "No damage seen",
                "unclear_label": "Can’t tell",
                "hint": "Draw a box around dents, tears, or crushed corners. Mark intact packages as No damage seen.",
            },
            "absence_rule_validated": True,
        },
        {
            "slot_key": "label",
            "title": "Check for a label",
            "mode": "new",
            "check_kind": combined_decision.CHECK_ABSENCE_CONCERN,
            "project_id": None,
            "app_id": None,
            "worked_example": {
                "prompt": "Can you see the label?",
                "negative_label": "Label missing",
                "unclear_label": "Can’t tell",
                "hint": "Draw a box around the shipping label. Only mark Label missing when the label area is clearly visible.",
            },
            "absence_rule_validated": True,
        },
    ]


def default_rule_config() -> dict[str, Any]:
    return {"rule_key": "package_two_check_v1", "require_confirmed_view": True}


def default_layout_config(title: str = "Check a package") -> dict[str, Any]:
    return {
        "title": title,
        "card_order": list(ALLOWED_LAYOUT_CARDS),
        "show_overlay_toggles": True,
        "show_help_copy": True,
    }


def _unique_workflow_slug(base: str) -> str:
    base = (slugify(base)[:60] or "workflow").strip("-") or "workflow"
    candidate, counter = base, 1
    while CombinedWorkflow.objects.filter(slug=candidate).exists():
        counter += 1
        candidate = f"{base}-{counter}"
    return candidate


def _canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _audit_actor(user):
    authenticated = getattr(user, "is_authenticated", False)
    return (user if authenticated else None), (user.pk if authenticated else None)


def _add_workflow_event(workflow: CombinedWorkflow, kind: str, *, user=None, version: WorkflowVersion | None = None, note: str = "") -> WorkflowEvent:
    actor, actor_id = _audit_actor(user)
    return WorkflowEvent.objects.create(
        workflow=workflow,
        workflow_version=version,
        kind=kind,
        note=note,
        actor=actor,
        actor_id_snapshot=actor_id,
    )


# -- C03: Cross-project + parent permissions -------------------------------------------------


def bound_projects(workflow: CombinedWorkflow, version: WorkflowVersion | None = None) -> list[Project]:
    """Return every Project referenced by this workflow's draft slots or frozen version."""
    ids: list[str] = []
    if version is not None:
        for b in version.bindings_snapshot or []:
            if b.get("project_id"):
                ids.append(str(b["project_id"]))
    else:
        for slot in workflow.slots or []:
            if slot.get("project_id"):
                ids.append(str(slot["project_id"]))
    if not ids:
        return []
    projects_by_id = {str(p.id): p for p in Project.objects.filter(id__in=ids)}
    return [projects_by_id[pid] for pid in dict.fromkeys(ids) if pid in projects_by_id]


def require_workflow_permission(
    user,
    workflow: CombinedWorkflow,
    action: str,
    *,
    version: WorkflowVersion | None = None,
) -> None:
    """Enforce permissions.py on the parent workflow AND every bound project (C03).

    Never grants access to one project through another.
    """
    if not permissions.can(user, action):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user), action), 403)
    for project in bound_projects(workflow, version=version):
        if not permissions.can(user, action, project):
            raise LifecycleError(
                f"You do not have {action} permission on bound project '{project.name}'.",
                403,
            )


# -- C01 & C06: Draft, slot, rule, and allowlisted layout validation -------------------------


def validate_rule_config(raw: Any) -> dict[str, Any]:
    if raw is None:
        return default_rule_config()
    if not isinstance(raw, dict):
        raise LifecycleError("rule_config must be a JSON object.", 400)
    unknown = set(raw) - ALLOWED_RULE_KEYS
    if unknown:
        raise LifecycleError(f"Unsupported rule_config field(s): {', '.join(sorted(unknown))}.", 400)
    rule_key = str(raw.get("rule_key", "package_two_check_v1")).strip()
    if rule_key != "package_two_check_v1":
        raise LifecycleError("Only the built-in package_two_check_v1 decision rule is supported.", 400)
    req_view = raw.get("require_confirmed_view", True)
    if not isinstance(req_view, bool):
        raise LifecycleError("require_confirmed_view must be true or false.", 400)
    return {"rule_key": rule_key, "require_confirmed_view": req_view}


def validate_layout_config(raw: Any, fallback_title: str = "Check a package") -> dict[str, Any]:
    """C06: Allowlisted layout validation. Hiding or reordering cards cannot disable checks or review."""
    if raw is None:
        return default_layout_config(fallback_title)
    if not isinstance(raw, dict):
        raise LifecycleError("layout_config must be a JSON object.", 400)
    unknown = set(raw) - ALLOWED_LAYOUT_KEYS
    if unknown:
        raise LifecycleError(f"Unsupported layout_config field(s): {', '.join(sorted(unknown))}.", 400)
    title = str(raw.get("title") or fallback_title).strip()
    if not title or len(title) > 120 or not title.isprintable():
        raise LifecycleError("layout_config.title must be 1–120 characters of plain text.", 400)
    order = raw.get("card_order", list(ALLOWED_LAYOUT_CARDS))
    if not isinstance(order, list) or len(order) != len(set(order)) or set(order) != REQUIRED_LAYOUT_CARDS:
        raise LifecycleError(
            "layout_config.card_order must include all five required cards exactly once: "
            f"{', '.join(ALLOWED_LAYOUT_CARDS)}. Hiding a card cannot disable a check, evidence, or review.",
            400,
        )
    show_toggles = raw.get("show_overlay_toggles", True)
    show_help = raw.get("show_help_copy", True)
    if not isinstance(show_toggles, bool) or not isinstance(show_help, bool):
        raise LifecycleError("Layout boolean flags must be true or false.", 400)
    return {
        "title": title,
        "card_order": list(order),
        "show_overlay_toggles": show_toggles,
        "show_help_copy": show_help,
    }


def _validate_slot_binding(slot: dict[str, Any], user, *, create_new_project: bool = True) -> dict[str, Any]:
    if not isinstance(slot, dict):
        raise LifecycleError("Each workflow slot must be a JSON object.", 400)
    unknown = set(slot) - ALLOWED_SLOT_KEYS
    if unknown:
        raise LifecycleError(f"Unsupported slot field(s): {', '.join(sorted(unknown))}.", 400)
    slot_key = str(slot.get("slot_key") or "").strip().lower()
    if not SLOT_KEY_PATTERN.match(slot_key):
        raise LifecycleError("slot_key must be 1–48 lowercase letters, digits, '-' or '_'.", 400)
    title = str(slot.get("title") or "").strip()
    if not title or len(title) > 120 or not title.isprintable():
        raise LifecycleError(f"Slot {slot_key!r} title must be 1–120 characters of plain text.", 400)
    mode = str(slot.get("mode") or "new").strip()
    if mode not in ("new", "reuse"):
        raise LifecycleError(f"Slot {slot_key!r} mode must be 'new' or 'reuse'.", 400)
    check_kind = str(slot.get("check_kind") or combined_decision.CHECK_PRESENCE_CONCERN).strip()
    if check_kind not in combined_decision.ALLOWED_CHECK_KINDS:
        raise LifecycleError(f"Slot {slot_key!r} has unsupported check_kind {check_kind!r}.", 400)
    absence_rule_validated = slot.get("absence_rule_validated", True)
    if not isinstance(absence_rule_validated, bool):
        raise LifecycleError("absence_rule_validated must be true or false.", 400)

    project_id = slot.get("project_id")
    app_id = slot.get("app_id")

    # If creating a new project inline through the existing ProjectCreateForm
    if mode == "new" and not project_id and slot.get("new_project") and create_new_project:
        new_proj = slot["new_project"]
        if not isinstance(new_proj, dict):
            raise LifecycleError("new_project must be a JSON object.", 400)
        form_data = {
            "name": new_proj.get("name") or title,
            "modality": "image",
            "recipe": "vision-detection",
            "task": new_proj.get("task") or f"Photo check: {title}",
            "labels_text": new_proj.get("labels_text") or (slot_key if slot_key else "item"),
        }
        form = ProjectCreateForm(form_data)
        if not form.is_valid():
            field, errs = next(iter(form.errors.items()))
            raise LifecycleError(f"Slot {slot_key!r} project invalid ({field}): {errs[0]}", 400)
        cleaned = form.cleaned_data.copy()
        recipe_key = cleaned.pop("recipe") or "vision-detection"
        project = Project.objects.create(recipe=recipe_key, **cleaned)
        project_id = str(project.id)

    # Validate referenced project if present
    if project_id:
        project = Project.objects.filter(id=project_id).first()
        if project is None:
            raise LifecycleError(f"Slot {slot_key!r} references an unknown project.", 404)
        if project.modality != "image" or (project.recipe and project.recipe != "vision-detection"):
            raise LifecycleError(
                f"Slot {slot_key!r} must use a photo box-detection project (vision-detection).",
                400,
            )
        if not permissions.can(user, permissions.VIEW, project):
            raise LifecycleError(f"You do not have access to project '{project.name}'.", 403)
        project_id = str(project.id)

    # Validate referenced app if present
    if app_id:
        app = InferenceApp.objects.select_related("project", "model_version").filter(id=app_id).first()
        if app is None:
            raise LifecycleError(f"Slot {slot_key!r} references an unknown check screen app.", 404)
        if project_id and str(app.project_id) != str(project_id):
            raise LifecycleError(f"Slot {slot_key!r} app does not belong to the selected project.", 400)
        project_id = str(app.project_id)
        if app.project.modality != "image" or (app.project.recipe and app.project.recipe != "vision-detection"):
            raise LifecycleError(f"Slot {slot_key!r} app must belong to a photo detection project.", 400)
        if app.config.get("output", "boxes") != "boxes":
            raise LifecycleError(
                f"Slot {slot_key!r} app outputs {app.config.get('output')!r}; combined photo checks require boxes.",
                400,
            )
        if not permissions.can(user, permissions.VIEW, app.project):
            raise LifecycleError(f"You do not have access to project '{app.project.name}'.", 403)
        app_id = str(app.id)

    worked_example = slot.get("worked_example") if isinstance(slot.get("worked_example"), dict) else {}
    return {
        "slot_key": slot_key,
        "title": title,
        "mode": mode,
        "check_kind": check_kind,
        "project_id": project_id,
        "app_id": app_id,
        "worked_example": worked_example,
        "absence_rule_validated": absence_rule_validated,
    }


def validate_slots(raw_slots: Any, user, *, create_new_projects: bool = True) -> list[dict[str, Any]]:
    if not isinstance(raw_slots, list) or len(raw_slots) != 2:
        raise LifecycleError("A combined workflow must have exactly two photo tool slots.", 400)
    normalized = [_validate_slot_binding(s, user, create_new_project=create_new_projects) for s in raw_slots]
    keys = [s["slot_key"] for s in normalized]
    if len(set(keys)) != 2:
        raise LifecycleError("The two slots must have distinct slot keys.", 400)
    pids = [s["project_id"] for s in normalized if s["project_id"]]
    if len(pids) == 2 and pids[0] == pids[1]:
        raise LifecycleError("The two slots must use two distinct photo tools (cannot pick the same project twice).", 400)
    aids = [s["app_id"] for s in normalized if s["app_id"]]
    if len(aids) == 2 and aids[0] == aids[1]:
        raise LifecycleError("The two slots must use two distinct check screens (cannot pick the same tool twice).", 400)
    return normalized


def create_workflow_draft(
    user,
    *,
    name: str = "Check a package",
    slug: str | None = None,
    template_key: str = "check-a-package",
    slots: list[dict[str, Any]] | None = None,
    rule_config: dict[str, Any] | None = None,
    layout_config: dict[str, Any] | None = None,
) -> CombinedWorkflow:
    name = inference_service.validate_name(name)
    if slug:
        if not isinstance(slug, str) or not SLUG_PATTERN.match(slug):
            raise LifecycleError("slug must be 2–80 characters: lower-case letters, digits and hyphens.", 400)
    else:
        slug = _unique_workflow_slug(name)

    with transaction.atomic():
        norm_slots = validate_slots(slots if slots is not None else default_package_slots(), user, create_new_projects=True)
        norm_rule = validate_rule_config(rule_config)
        norm_layout = validate_layout_config(layout_config, fallback_title=name)
        try:
            wf = CombinedWorkflow.objects.create(
                name=name,
                slug=slug,
                template_key=str(template_key or "check-a-package")[:64],
                status=CombinedWorkflow.DRAFT,
                revision=1,
                slots=norm_slots,
                rule_config=norm_rule,
                layout_config=norm_layout,
                created_by=user if getattr(user, "is_authenticated", False) else None,
            )
        except IntegrityError:
            raise LifecycleError(f"Slug {slug!r} is already used by another workflow.", 409) from None
        _add_workflow_event(wf, WorkflowEvent.CREATED, user=user, note="Draft created.")
        return wf


def update_workflow_draft(
    workflow: CombinedWorkflow,
    user,
    *,
    expected_revision: int,
    name: str | None = None,
    slots: list[dict[str, Any]] | None = None,
    rule_config: dict[str, Any] | None = None,
    layout_config: dict[str, Any] | None = None,
) -> CombinedWorkflow:
    require_workflow_permission(user, workflow, permissions.TRAIN)
    with transaction.atomic():
        locked = CombinedWorkflow.objects.select_for_update().get(pk=workflow.pk)
        if locked.revision != expected_revision:
            raise LifecycleError("This workflow changed in another tab. Reload before saving.", 409)
        if name is not None:
            locked.name = inference_service.validate_name(name)
        if slots is not None:
            locked.slots = validate_slots(slots, user, create_new_projects=True)
            # Re-check permissions on any newly added bound project too
            for proj in bound_projects(locked):
                if not permissions.can(user, permissions.TRAIN, proj):
                    raise LifecycleError(f"You need Trainer permission on '{proj.name}' to edit this workflow.", 403)
        if rule_config is not None:
            locked.rule_config = validate_rule_config(rule_config)
        if layout_config is not None:
            locked.layout_config = validate_layout_config(layout_config, fallback_title=locked.name)
        locked.revision += 1
        locked.save(update_fields=("name", "slots", "rule_config", "layout_config", "revision", "updated_at"))
        return locked


# -- C02: Freeze WorkflowVersion & C07: Test / Activate / Invalidate -------------------------


def _build_binding_snapshot(slot: dict[str, Any]) -> dict[str, Any]:
    if not slot.get("project_id") or not slot.get("app_id"):
        raise LifecycleError(
            f"Slot '{slot['title']}' is not finished yet. Select or train an approved photo tool first.",
            409,
        )
    app = InferenceApp.objects.select_related("project", "model_version").filter(id=slot["app_id"]).first()
    if app is None or str(app.project_id) != str(slot["project_id"]):
        raise LifecycleError(f"Slot '{slot['title']}' points to a missing check screen.", 409)
    if app.status != InferenceApp.ACTIVE:
        raise LifecycleError(f"Slot '{slot['title']}' check screen is archived. Activate it first.", 409)
    model = app.model_version
    if model.stage != ModelVersion.APPROVED:
        raise LifecycleError(
            f"Slot '{slot['title']}' model v{model.version} is {model.stage}, not approved. "
            "Approve it before combining.",
            409,
        )
    if app.config.get("output", "boxes") != "boxes":
        raise LifecycleError(f"Slot '{slot['title']}' must output boxes.", 400)

    return {
        "slot_key": slot["slot_key"],
        "title": slot["title"],
        "check_kind": slot["check_kind"],
        "absence_rule_validated": bool(slot.get("absence_rule_validated", True)),
        "project_id": str(app.project_id),
        "project_name": app.project.name,
        "app_id": str(app.id),
        "app_slug": app.slug,
        "model_version_id": str(model.id),
        "model_version_number": model.version,
        "backend": model.backend,
        "artifact_sha256": model.artifact_sha256,
        "label_names": list(model.label_names),
        "displayed_labels": list(app.config.get("displayed_labels") or model.label_names),
        "confidence_threshold": float(app.config.get("confidence_threshold", 0.5)),
        "output": app.config.get("output", "boxes"),
        "input_policy": {
            "accepted_inputs": list(app.config.get("accepted_inputs") or inference_schema.ACCEPTED_INPUTS),
        },
        "config_snapshot": dict(app.config),
    }


def freeze_workflow_version(workflow: CombinedWorkflow, user) -> WorkflowVersion:
    """Create a new immutable WorkflowVersion from the current draft slots, rule, and layout (C02)."""
    require_workflow_permission(user, workflow, permissions.TRAIN)
    with transaction.atomic():
        locked = CombinedWorkflow.objects.select_for_update().get(pk=workflow.pk)
        if len(locked.slots or []) != 2:
            raise LifecycleError("Both photo tools must be configured before freezing a version.", 409)
        bindings = [_build_binding_snapshot(slot) for slot in locked.slots]
        if bindings[0]["project_id"] == bindings[1]["project_id"] or bindings[0]["app_id"] == bindings[1]["app_id"]:
            raise LifecycleError("The two slots must use two distinct photo tools.", 400)
        rule = validate_rule_config(locked.rule_config)
        layout = validate_layout_config(locked.layout_config, fallback_title=locked.name)
        digest = _canonical_sha256({"bindings": bindings, "rule": rule, "layout": layout})
        next_ver = (locked.versions.order_by("-version").values_list("version", flat=True).first() or 0) + 1
        actor, actor_id = _audit_actor(user)
        version = WorkflowVersion.objects.create(
            workflow=locked,
            version=next_ver,
            bindings_snapshot=bindings,
            rule_snapshot=rule,
            layout_snapshot=layout,
            version_sha256=digest,
            created_by=actor,
            created_by_snapshot=actor_id,
        )
        _add_workflow_event(locked, WorkflowEvent.VERSION_FROZEN, user=user, version=version, note=f"Frozen v{next_ver}.")
        return version


def validate_version_bindings_current(version: WorkflowVersion) -> tuple[bool, list[str]]:
    """C07: Check if all pinned models & apps in a WorkflowVersion are still approved & active.

    Never silently moves the workflow to a new model.
    """
    problems: list[str] = []
    for binding in version.bindings_snapshot or []:
        app = InferenceApp.objects.select_related("model_version").filter(id=binding["app_id"]).first()
        model = ModelVersion.objects.filter(id=binding["model_version_id"]).first()
        if model is None:
            problems.append(f"{binding['title']}: pinned model version no longer exists.")
            continue
        if model.stage != ModelVersion.APPROVED:
            problems.append(
                f"{binding['title']}: pinned model v{model.version} is now {model.stage} (not approved). "
                "Retest and approve a new pairing, or restore the previous model first."
            )
        if model.artifact_sha256 != binding.get("artifact_sha256"):
            problems.append(f"{binding['title']}: model artifact checksum changed.")
        if app is None or app.status != InferenceApp.ACTIVE:
            problems.append(f"{binding['title']}: check screen is missing or archived.")
        elif str(app.model_version_id) != str(binding["model_version_id"]):
            problems.append(
                f"{binding['title']}: check screen now points to a newer model (v{app.model_version.version}). "
                "Freeze a new workflow version and run a combined test before activating."
            )
    return (len(problems) == 0), problems


def activate_workflow_version(workflow: CombinedWorkflow, version: WorkflowVersion, user, *, note: str = "") -> CombinedWorkflow:
    """C07 + C03: Require a successful combined test, APPROVE permission on parent & both projects,
    and second-person approval when ATHENA_APPROVAL_REQUIRES_SECOND_PERSON is enabled."""
    require_workflow_permission(user, workflow, permissions.APPROVE, version=version)
    note = training_lifecycle.clean_note(note, required=False, what="Activation note")
    if version.workflow_id != workflow.id:
        raise LifecycleError("That version belongs to a different workflow.", 404)

    ok, problems = validate_version_bindings_current(version)
    if not ok:
        raise LifecycleError("Cannot activate: " + " ".join(problems), 409)

    has_passed_test = CaseRun.objects.filter(
        workflow=workflow,
        workflow_version=version,
        is_test_run=True,
        status=CaseRun.COMPLETED,
    ).exists()
    if not has_passed_test:
        raise LifecycleError(
            "Run a successful combined test on this version before activating it for operators.",
            409,
        )

    if permissions.requires_second_person():
        if version.created_by_snapshot is not None and getattr(user, "pk", None) == version.created_by_snapshot:
            raise LifecycleError(
                "Second-person approval is enabled: a different Approver must activate this workflow version.",
                403,
            )

    with transaction.atomic():
        locked = CombinedWorkflow.objects.select_for_update().get(pk=workflow.pk)
        locked.active_version = version
        locked.status = CombinedWorkflow.ACTIVE
        locked.save(update_fields=("active_version", "status", "updated_at"))
        _add_workflow_event(
            locked,
            WorkflowEvent.ACTIVATED,
            user=user,
            version=version,
            note=note or f"Activated v{version.version}.",
        )
        return locked


def rollback_workflow_version(workflow: CombinedWorkflow, target_version: WorkflowVersion, user, *, note: str = "") -> CombinedWorkflow:
    """D03: Roll back to an earlier frozen WorkflowVersion. If a pinned model was retired,
    require restoring its approval through the existing model lifecycle first."""
    require_workflow_permission(user, workflow, permissions.APPROVE, version=target_version)
    note = training_lifecycle.clean_note(note, required=True, what="A rollback note")
    if target_version.workflow_id != workflow.id:
        raise LifecycleError("That version belongs to a different workflow.", 404)

    problems: list[str] = []
    for binding in target_version.bindings_snapshot or []:
        model = ModelVersion.objects.filter(id=binding["model_version_id"]).first()
        if model is None:
            problems.append(f"{binding['title']}: pinned model is missing.")
        elif model.stage != ModelVersion.APPROVED:
            problems.append(
                f"{binding['title']}: model v{model.version} is {model.stage}. "
                "Restore its eligibility through the project's model rollback/approval lifecycle first."
            )
    if problems:
        raise LifecycleError("Cannot roll back yet: " + " ".join(problems), 409)

    with transaction.atomic():
        locked = CombinedWorkflow.objects.select_for_update().get(pk=workflow.pk)
        locked.active_version = target_version
        locked.status = CombinedWorkflow.ACTIVE
        locked.save(update_fields=("active_version", "status", "updated_at"))
        _add_workflow_event(
            locked,
            WorkflowEvent.ROLLED_BACK,
            user=user,
            version=target_version,
            note=note,
        )
        return locked


# -- C04 & C05: Combined Case Execution ------------------------------------------------------


def _validate_and_store_case_image(uploaded_file) -> tuple[dict[str, Any] | None, str]:
    """Validate one uploaded photo once and store a single protected file.

    Returns (info_dict, "") on success or (None, error_reason) if the input is missing/unusable.
    """
    from .views import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS

    if uploaded_file is None:
        return None, "No photo was attached."
    raw = uploaded_file.read()
    if not raw:
        return None, "The uploaded file is empty."
    if len(raw) > MAX_IMAGE_BYTES:
        return None, f"Photo exceeds the {MAX_IMAGE_BYTES // (1024 * 1024)} MB limit."
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            width, height = img.size
    except Exception:  # noqa: BLE001
        return None, "The uploaded file is not a readable JPEG, PNG, or WebP photo."
    fmt_map = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}
    if fmt not in fmt_map:
        return None, f"Unsupported image format {fmt or 'unknown'}. Upload JPEG, PNG, or WebP."
    if width * height > MAX_IMAGE_PIXELS:
        return None, "Photo dimensions exceed the maximum allowed pixel count."

    content_type, ext = fmt_map[fmt]
    digest = hashlib.sha256(raw).hexdigest()
    filename = (getattr(uploaded_file, "name", "") or f"package{ext}")[:255]
    key = f"combined_cases/{uuid.uuid4().hex}{ext}"
    saved_key = default_storage.save(key, ContentFile(raw))
    return {
        "image_key": saved_key,
        "image_sha256": digest,
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(raw),
        "width": width,
        "height": height,
    }, ""


def submit_case_run(
    workflow: CombinedWorkflow,
    user,
    uploaded_file,
    *,
    version: WorkflowVersion | None = None,
    idempotency_key: str = "",
    view_confirmed: bool = True,
    is_test_run: bool = False,
    run_sync: bool = False,
    backend_overrides: dict[str, Any] | None = None,
) -> tuple[CaseRun, bool]:
    """Submit one photo to both bound tools (C04).

    Returns (case_run, created). Reuses an existing CaseRun when idempotency_key matches.
    """
    target_version = version or workflow.active_version
    if target_version is None:
        raise LifecycleError("Freeze a workflow version before running checks.", 409)
    if target_version.workflow_id != workflow.id:
        raise LifecycleError("That workflow version does not belong to this workflow.", 404)

    required_action = permissions.TRAIN if is_test_run else permissions.LABEL
    require_workflow_permission(user, workflow, required_action, version=target_version)

    if not is_test_run:
        if workflow.status != CombinedWorkflow.ACTIVE or workflow.active_version_id != target_version.id:
            raise LifecycleError("This workflow is not active. Activate a tested version first.", 409)

    ok, problems = validate_version_bindings_current(target_version)
    if not ok:
        if not is_test_run and workflow.status == CombinedWorkflow.ACTIVE:
            CombinedWorkflow.objects.filter(pk=workflow.pk).update(status=CombinedWorkflow.NEEDS_RETEST)
            _add_workflow_event(
                workflow,
                WorkflowEvent.INVALIDATED,
                user=user,
                version=target_version,
                note=" ".join(problems),
            )
        raise LifecycleError("Pairing is no longer valid: " + " ".join(problems), 409)

    idem = str(idempotency_key or "").strip()[:128]
    if idem:
        existing = CaseRun.objects.filter(workflow=workflow, idempotency_key=idem).first()
        if existing is not None:
            return existing, False

    img_info, img_error = _validate_and_store_case_image(uploaded_file)
    actor, actor_id = _audit_actor(user)

    with transaction.atomic():
        if idem:
            existing = CaseRun.objects.filter(workflow=workflow, idempotency_key=idem).first()
            if existing is not None:
                return existing, False

        if img_info is None:
            # Section 5: A submitted case with no usable input gets a review record and a request for another photo.
            decision = combined_decision.combine_outcomes(None, None, input_usable=False, view_confirmed=False)
            case = CaseRun.objects.create(
                workflow=workflow,
                workflow_version=target_version,
                idempotency_key=idem,
                is_test_run=is_test_run,
                status=CaseRun.COMPLETED,
                input_usable=False,
                view_confirmed=False,
                recommendation=decision["recommendation"],
                reason_codes=decision["reason_codes"],
                summary_text=f"{decision['summary_text']} ({img_error})" if img_error else decision["summary_text"],
                decision_snapshot=decision,
                review_status=CaseRun.REVIEW_PENDING,
                created_by=actor,
                finished_at=timezone.now(),
            )
            CaseReview.objects.create(
                case_run=case,
                action=CaseReview.QUEUED,
                outcome=CaseRun.REC_NEEDS_REVIEW,
                note=img_error or "Unusable photo submitted; retake required.",
                actor=actor,
                actor_id_snapshot=actor_id,
            )
            return case, True

        case = CaseRun.objects.create(
            workflow=workflow,
            workflow_version=target_version,
            idempotency_key=idem,
            is_test_run=is_test_run,
            status=CaseRun.CHECKING,
            image_key=img_info["image_key"],
            image_sha256=img_info["image_sha256"],
            filename=img_info["filename"],
            content_type=img_info["content_type"],
            size_bytes=img_info["size_bytes"],
            width=img_info["width"],
            height=img_info["height"],
            view_confirmed=bool(view_confirmed),
            input_usable=True,
            recommendation=CaseRun.REC_CHECKING,
            reason_codes=["checking_in_progress"],
            summary_text="Checking both tools. No provisional clearance is shown while work is underway.",
            review_status=CaseRun.REVIEW_NOT_REQUIRED,
            created_by=actor,
        )

        created_steps: list[CaseStep] = []
        for binding in target_version.bindings_snapshot:
            app = InferenceApp.objects.get(id=binding["app_id"])
            model = ModelVersion.objects.get(id=binding["model_version_id"])
            obs = ObservationRecord.objects.create(
                app=app,
                model_version=model,
                status=ObservationRecord.QUEUED,
                image_key=img_info["image_key"],
                image_sha256=img_info["image_sha256"],
                filename=img_info["filename"],
                content_type=img_info["content_type"],
                size_bytes=img_info["size_bytes"],
                width=img_info["width"],
                height=img_info["height"],
                config_snapshot=binding["config_snapshot"],
                created_by=actor,
            )
            step = CaseStep.objects.create(
                case_run=case,
                slot_key=binding["slot_key"],
                project_id=binding["project_id"],
                app=app,
                model_version=model,
                observation=obs,
                binding_snapshot=binding,
                status=CaseStep.QUEUED,
            )
            created_steps.append(step)

    if run_sync:
        overrides = backend_overrides or {}
        for step in created_steps:
            obs = step.observation
            if obs is None:
                continue
            ObservationRecord.objects.filter(pk=obs.pk, status=ObservationRecord.QUEUED).update(
                status=ObservationRecord.RUNNING, started_at=timezone.now()
            )
            obs.refresh_from_db()
            inference_runner.process_observation(obs, backend=overrides.get(step.slot_key))
        case = recompute_case_run(case)

    return case, True


def recompute_case_run(case_run: CaseRun) -> CaseRun:
    """Sync child CaseSteps from their ObservationRecords and apply the Section 5 decision table.

    Guard: A late response CANNOT rewrite an already reviewed case (C04).
    """
    with transaction.atomic():
        locked = CaseRun.objects.select_for_update().get(pk=case_run.pk)
        if not locked.input_usable:
            return locked

        steps = list(locked.steps.select_related("observation").order_by("created_at", "id"))
        evaluations: list[combined_decision.StepEvaluation] = []
        any_running = False

        for step in steps:
            obs = step.observation
            binding = step.binding_snapshot or {}
            # Sync status from observation unless already explicitly marked timed_out/stale
            if obs is not None and step.status not in (CaseStep.TIMED_OUT, CaseStep.STALE):
                mapped = {
                    ObservationRecord.QUEUED: CaseStep.QUEUED,
                    ObservationRecord.RUNNING: CaseStep.RUNNING,
                    ObservationRecord.SUCCEEDED: CaseStep.SUCCEEDED,
                    ObservationRecord.FAILED: CaseStep.FAILED,
                }.get(obs.status, CaseStep.FAILED)
                if mapped != step.status or (obs.error and obs.error != step.error):
                    step.status = mapped
                    step.error = obs.error or ""
                    if mapped in (CaseStep.SUCCEEDED, CaseStep.FAILED) and step.finished_at is None:
                        step.finished_at = obs.finished_at or timezone.now()

            if step.status in (CaseStep.QUEUED, CaseStep.RUNNING):
                any_running = True

            ev = combined_decision.evaluate_step_output(
                slot_key=step.slot_key,
                title=binding.get("title") or step.slot_key,
                check_kind=binding.get("check_kind") or combined_decision.CHECK_PRESENCE_CONCERN,
                status=step.status,
                predictions=list(obs.predictions) if obs and step.status == CaseStep.SUCCEEDED else [],
                displayed_labels=list(binding.get("displayed_labels") or []),
                confidence_threshold=float(binding.get("confidence_threshold", 0.5)),
                view_confirmed=bool(locked.view_confirmed),
                absence_rule_validated=bool(binding.get("absence_rule_validated", True)),
            )
            step.outcome = ev.outcome
            step.reason_code = ev.reason_code
            step.reason_text = ev.reason_text
            step.save(update_fields=("status", "outcome", "reason_code", "reason_text", "error", "finished_at"))
            evaluations.append(ev)

        # Late-response guard: if a human reviewer already resolved this case, preserve their review!
        if locked.review_status == CaseRun.REVIEW_RESOLVED:
            return locked

        first_ev = evaluations[0] if len(evaluations) > 0 else None
        second_ev = evaluations[1] if len(evaluations) > 1 else None
        decision = combined_decision.combine_outcomes(
            first_ev,
            second_ev,
            input_usable=locked.input_usable,
            view_confirmed=locked.view_confirmed,
        )

        locked.recommendation = decision["recommendation"]
        locked.reason_codes = decision["reason_codes"]
        locked.summary_text = decision["summary_text"]
        locked.decision_snapshot = decision

        if any_running:
            locked.status = CaseRun.CHECKING
        else:
            locked.status = CaseRun.COMPLETED
            if locked.finished_at is None:
                locked.finished_at = timezone.now()

        # Queue exactly once when decision requires review (D01)
        if not any_running and decision["queue_for_review"] and locked.review_status == CaseRun.REVIEW_NOT_REQUIRED:
            locked.review_status = CaseRun.REVIEW_PENDING
            already_queued = locked.reviews.filter(action=CaseReview.QUEUED).exists()
            if not already_queued:
                CaseReview.objects.create(
                    case_run=locked,
                    action=CaseReview.QUEUED,
                    outcome=locked.recommendation,
                    note=locked.summary_text,
                )

        locked.save(
            update_fields=(
                "status",
                "recommendation",
                "reason_codes",
                "summary_text",
                "decision_snapshot",
                "review_status",
                "finished_at",
            )
        )

        # Record test pass event for combined test runs
        if locked.is_test_run and locked.status == CaseRun.COMPLETED:
            if not WorkflowEvent.objects.filter(
                workflow=locked.workflow,
                workflow_version=locked.workflow_version,
                kind=WorkflowEvent.TEST_PASSED,
            ).exists():
                _add_workflow_event(
                    locked.workflow,
                    WorkflowEvent.TEST_PASSED,
                    user=locked.created_by,
                    version=locked.workflow_version,
                    note=f"Combined test case {locked.id} completed ({locked.recommendation}).",
                )
        return locked


def retry_failed_step(case_run: CaseRun, slot_key: str, user, *, run_sync: bool = False, backend=None) -> CaseRun:
    """C04: Retry one failed/timed-out branch while preserving the successful sibling."""
    require_workflow_permission(user, case_run.workflow, permissions.LABEL, version=case_run.workflow_version)
    with transaction.atomic():
        locked = CaseRun.objects.select_for_update().get(pk=case_run.pk)
        if locked.review_status == CaseRun.REVIEW_RESOLVED:
            raise LifecycleError("This case has already been reviewed and resolved. Reopen it before retrying.", 409)
        step = locked.steps.select_for_update().filter(slot_key=slot_key).first()
        if step is None:
            raise LifecycleError(f"Unknown check slot {slot_key!r}.", 404)
        if step.status not in (CaseStep.FAILED, CaseStep.TIMED_OUT):
            raise LifecycleError(f"Slot {slot_key!r} is {step.status}; only failed or timed-out checks can be retried.", 409)
        if step.retry_count >= MAX_STEP_RETRIES:
            raise LifecycleError(f"Maximum retries ({MAX_STEP_RETRIES}) reached for {slot_key!r}. Request a retake.", 409)
        actor, _ = _audit_actor(user)
        new_obs = ObservationRecord.objects.create(
            app=step.app,
            model_version=step.model_version,
            status=ObservationRecord.QUEUED,
            image_key=locked.image_key,
            image_sha256=locked.image_sha256,
            filename=locked.filename,
            content_type=locked.content_type,
            size_bytes=locked.size_bytes,
            width=locked.width,
            height=locked.height,
            config_snapshot=step.binding_snapshot["config_snapshot"],
            created_by=actor,
        )
        step.observation = new_obs
        step.status = CaseStep.QUEUED
        step.outcome = CaseStep.OUTCOME_UNKNOWN
        step.error = ""
        step.retry_count += 1
        step.finished_at = None
        step.save(update_fields=("observation", "status", "outcome", "error", "retry_count", "finished_at"))
        locked.status = CaseRun.CHECKING
        locked.recommendation = CaseRun.REC_CHECKING
        locked.save(update_fields=("status", "recommendation"))

    if run_sync:
        ObservationRecord.objects.filter(pk=new_obs.pk, status=ObservationRecord.QUEUED).update(
            status=ObservationRecord.RUNNING, started_at=timezone.now()
        )
        new_obs.refresh_from_db()
        inference_runner.process_observation(new_obs, backend=backend)
        return recompute_case_run(case_run)
    return recompute_case_run(case_run)


def expire_timed_out_cases(*, timeout_seconds: int | None = None) -> int:
    """C04: Bound elapsed time; mark stale running/queued steps as timed_out and queue for review."""
    limit = timeout_seconds if timeout_seconds is not None else training_settings()["INFERENCE_TIMEOUT_SECONDS"] * 2
    cutoff = timezone.now() - timedelta(seconds=limit)
    stale_cases = list(CaseRun.objects.filter(status=CaseRun.CHECKING, created_at__lt=cutoff))
    count = 0
    for case in stale_cases:
        updated = case.steps.filter(status__in=(CaseStep.QUEUED, CaseStep.RUNNING)).update(
            status=CaseStep.TIMED_OUT,
            finished_at=timezone.now(),
            error="This check timed out before finishing.",
        )
        if updated:
            recompute_case_run(case)
            count += 1
    return count


# -- D01: Human Review Queue -----------------------------------------------------------------


def review_case_action(
    case_run: CaseRun,
    user,
    *,
    action: str,
    expected_revision: int,
    outcome: str = "",
    note: str = "",
    reassign_to_user=None,
) -> CaseRun:
    """D01: Claim, reassign, confirm, override, request retake, or reopen with optimistic concurrency."""
    require_workflow_permission(user, case_run.workflow, permissions.LABEL, version=case_run.workflow_version)
    allowed_actions = {"claim", "reassign", "confirm", "override", "retake", "reopen"}
    if action not in allowed_actions:
        raise LifecycleError(f"Unsupported review action {action!r}.", 400)

    require_note = action in ("override", "retake", "reopen")
    note = training_lifecycle.clean_note(note, required=require_note, what="A reason")
    actor, actor_id = _audit_actor(user)

    with transaction.atomic():
        locked = CaseRun.objects.select_for_update().get(pk=case_run.pk)
        if locked.review_revision != expected_revision:
            raise LifecycleError(
                "Another reviewer updated this case while you were looking at it. Reload to see the latest state.",
                409,
            )

        if action == "claim":
            if locked.review_status == CaseRun.REVIEW_RESOLVED:
                raise LifecycleError("This case is already resolved. Reopen it first if needed.", 409)
            if locked.review_status == CaseRun.REVIEW_CLAIMED and locked.claimed_by_id and locked.claimed_by_id != actor_id:
                raise LifecycleError("Another reviewer has already claimed this case. Use reassign if needed.", 409)
            locked.review_status = CaseRun.REVIEW_CLAIMED
            locked.claimed_by = actor
            locked.claimed_at = timezone.now()
            review_action = CaseReview.CLAIMED
            review_outcome = ""
        elif action == "reassign":
            if reassign_to_user is None or not getattr(reassign_to_user, "is_authenticated", False):
                raise LifecycleError("Select a valid reviewer to reassign this case to.", 400)
            locked.review_status = CaseRun.REVIEW_CLAIMED
            locked.claimed_by = reassign_to_user
            locked.claimed_at = timezone.now()
            review_action = CaseReview.REASSIGNED
            review_outcome = f"u{reassign_to_user.pk}"
        elif action == "confirm":
            locked.review_status = CaseRun.REVIEW_RESOLVED
            locked.resolved_outcome = outcome or "confirmed"
            locked.resolved_at = timezone.now()
            if locked.claimed_by_id is None:
                locked.claimed_by = actor
                locked.claimed_at = timezone.now()
            review_action = CaseReview.CONFIRMED
            review_outcome = locked.resolved_outcome
        elif action == "override":
            if outcome not in ("overridden_clear", "overridden_hold", "overridden_two_concerns"):
                raise LifecycleError(
                    "Override outcome must be overridden_clear, overridden_hold, or overridden_two_concerns.",
                    400,
                )
            locked.review_status = CaseRun.REVIEW_RESOLVED
            locked.resolved_outcome = outcome
            locked.resolved_at = timezone.now()
            review_action = CaseReview.OVERRIDDEN
            review_outcome = outcome
        elif action == "retake":
            locked.review_status = CaseRun.REVIEW_RETAKE
            locked.resolved_outcome = "retake_requested"
            locked.resolved_at = timezone.now()
            review_action = CaseReview.RETAKE_REQUESTED
            review_outcome = "retake_requested"
        else:  # reopen
            if locked.review_status not in (CaseRun.REVIEW_RESOLVED, CaseRun.REVIEW_RETAKE):
                raise LifecycleError("Only resolved or retake-requested cases can be reopened.", 409)
            locked.review_status = CaseRun.REVIEW_PENDING
            locked.claimed_by = None
            locked.claimed_at = None
            locked.resolved_outcome = ""
            locked.resolved_at = None
            review_action = CaseReview.REOPENED
            review_outcome = ""

        locked.review_revision += 1
        locked.save(
            update_fields=(
                "review_status",
                "review_revision",
                "claimed_by",
                "claimed_at",
                "resolved_outcome",
                "resolved_at",
            )
        )
        CaseReview.objects.create(
            case_run=locked,
            action=review_action,
            outcome=review_outcome,
            note=note,
            actor=actor,
            actor_id_snapshot=actor_id,
        )
        return locked


# -- D02: Per-Tool Feedback Routing (Separate from Overall Case Decision) --------------------


def record_case_tool_feedback(
    case_run: CaseRun,
    user,
    *,
    slot_key: str,
    verdict: str,
    prediction_index: int | None = None,
    label: str = "",
    box: dict[str, float] | None = None,
    note: str = "",
    send_to_project: bool = True,
) -> dict[str, Any]:
    """D02: Record per-tool Correct / False alarm / Missed item on ONLY the affected tool's
    ObservationRecord and optionally import it into ONLY that project as pending review.

    Idempotent on repeated import; never changes model weights.
    """
    step = case_run.steps.select_related("observation", "project", "app").filter(slot_key=slot_key).first()
    if step is None:
        raise LifecycleError(f"Unknown tool slot {slot_key!r}.", 404)
    if not permissions.can(user, permissions.LABEL, step.project):
        raise LifecycleError(f"You need Labeler permission on '{step.project.name}' to record feedback.", 403)
    if step.observation is None:
        raise LifecycleError("This check has no observation record to attach feedback to.", 409)

    verdict_map = {
        "correct": FeedbackRecord.TRUE_POSITIVE,
        "true_positive": FeedbackRecord.TRUE_POSITIVE,
        "false_alarm": FeedbackRecord.FALSE_POSITIVE,
        "false_positive": FeedbackRecord.FALSE_POSITIVE,
        "missed_item": FeedbackRecord.FALSE_NEGATIVE,
        "false_negative": FeedbackRecord.FALSE_NEGATIVE,
    }
    mapped_verdict = verdict_map.get(str(verdict or "").strip().lower())
    if not mapped_verdict:
        raise LifecycleError("verdict must be correct, false_alarm, or missed_item.", 400)

    note = training_lifecycle.clean_note(note, required=False, what="Feedback note")
    obs = step.observation
    actor, actor_id = _audit_actor(user)

    # Validate prediction index or missed label
    chosen_label = str(label or "").strip()
    if mapped_verdict in (FeedbackRecord.TRUE_POSITIVE, FeedbackRecord.FALSE_POSITIVE):
        preds = obs.predictions or []
        if prediction_index is None:
            if preds:
                prediction_index = int(preds[0].get("index", 0))
                chosen_label = chosen_label or str(preds[0].get("label") or "")
            else:
                prediction_index = 0
                chosen_label = chosen_label or (step.binding_snapshot.get("displayed_labels") or [""])[0]
        else:
            matched = next((p for p in preds if int(p.get("index", -1)) == int(prediction_index)), None)
            if matched:
                chosen_label = chosen_label or str(matched.get("label") or "")
    else:
        prediction_index = None
        if not chosen_label:
            chosen_label = (step.binding_snapshot.get("displayed_labels") or [""])[0]

    record = FeedbackRecord.objects.create(
        observation=obs,
        prediction_index=prediction_index,
        label=chosen_label,
        box=box if mapped_verdict == FeedbackRecord.FALSE_NEGATIVE else None,
        verdict=mapped_verdict,
        note=note,
        decided_by=actor,
        decided_by_snapshot=actor_id,
    )
    CaseReview.objects.create(
        case_run=case_run,
        action=CaseReview.TOOL_FEEDBACK,
        outcome=mapped_verdict,
        note=note or f"Tool feedback on {step.slot_key}: {verdict}",
        metadata={"slot_key": step.slot_key, "project_id": str(step.project_id), "feedback_id": str(record.id)},
        actor=actor,
        actor_id_snapshot=actor_id,
    )

    import_result = None
    if send_to_project and obs.status == ObservationRecord.SUCCEEDED:
        import_result = feedback_import.import_corrections(step.project, user, [obs.id])

    return {
        "feedback": inference_service.feedback_data(record),
        "slot_key": step.slot_key,
        "project_id": str(step.project_id),
        "import": import_result,
    }


# -- B01, B03, B04, B06: Shared Photo Batch, Coordinated Splits, Orchestrated Teach & Sample -


def import_shared_photo_batch(
    workflow: CombinedWorkflow,
    user,
    files: list[Any],
    *,
    source: str = "",
    permission_to_use: bool = True,
    capture_groups: dict[str, str] | None = None,
) -> dict[str, Any]:
    """B01: Validate each photo individually, reject corrupt/oversized files per-item,
    and copy valid photos into both bound projects without copying annotations between tasks."""
    from .views import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS

    require_workflow_permission(user, workflow, permissions.LABEL)
    projects = bound_projects(workflow)
    if not projects:
        raise LifecycleError("Select or create at least one photo tool before uploading a shared batch.", 409)
    if not permission_to_use:
        raise LifecycleError("Confirm permission to use these photos before importing them.", 400)

    groups_map = capture_groups or {}
    batch = SharedPhotoBatch.objects.create(
        workflow=workflow,
        name=f"{workflow.name} batch",
        source=str(source or "upload")[:120],
        permission_to_use=True,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )

    accepted_items: list[dict[str, Any]] = []
    rejected_items: list[dict[str, Any]] = []

    for f in files:
        filename = (getattr(f, "name", "") or "photo.png")[:255]
        raw = f.read()
        if not raw:
            rejected_items.append({"filename": filename, "error": "File is empty."})
            continue
        if len(raw) > MAX_IMAGE_BYTES:
            rejected_items.append({"filename": filename, "error": f"Exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MB limit."})
            continue
        try:
            with Image.open(io.BytesIO(raw)) as img:
                img.verify()
            with Image.open(io.BytesIO(raw)) as img:
                fmt = (img.format or "").upper()
                width, height = img.size
        except Exception:  # noqa: BLE001
            rejected_items.append({"filename": filename, "error": "Not a readable JPEG, PNG, or WebP photo."})
            continue
        fmt_map = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}
        if fmt not in fmt_map:
            rejected_items.append({"filename": filename, "error": f"Unsupported image format {fmt or 'unknown'}."})
            continue
        if width * height > MAX_IMAGE_PIXELS:
            rejected_items.append({"filename": filename, "error": "Image dimensions exceed pixel limit."})
            continue

        content_type, ext = fmt_map[fmt]
        digest = hashlib.sha256(raw).hexdigest()
        group = str(groups_map.get(filename) or f"pkg-{digest[:12]}")[:80]

        created_assets: dict[str, str] = {}
        for project in projects:
            key = f"projects/{project.id}/assets/{uuid.uuid4().hex}{ext}"
            saved_key = default_storage.save(key, ContentFile(raw))
            asset = Asset.objects.create(
                project=project,
                filename=filename,
                storage_key=saved_key,
                content_type=content_type,
                sha256=digest,
                size_bytes=len(raw),
                width=width,
                height=height,
                metadata={
                    "batch_id": str(batch.id),
                    "source": batch.source,
                    "permission_to_use": True,
                    "capture_group": group,
                },
            )
            created_assets[str(project.id)] = str(asset.id)

        accepted_items.append(
            {
                "filename": filename,
                "sha256": digest,
                "capture_group": group,
                "width": width,
                "height": height,
                "asset_ids_by_project": created_assets,
            }
        )

    return {
        "batch_id": str(batch.id),
        "accepted": accepted_items,
        "rejected": rejected_items,
        "accepted_count": len(accepted_items),
        "rejected_count": len(rejected_items),
    }


def compute_coordinated_splits(workflow: CombinedWorkflow, user, *, seed: int = 42) -> dict[str, Any]:
    """B03: Hold entire capture groups / near-duplicate digests together across both projects
    and reserve an untouched final_holdout set that neither tool trains or tunes on."""
    require_workflow_permission(user, workflow, permissions.LABEL)
    projects = bound_projects(workflow)
    if len(projects) < 1:
        raise LifecycleError("No bound projects found for this workflow.", 409)

    groups: list[str] = []
    seen: set[str] = set()
    for project in projects:
        for asset in project.assets.order_by("created_at", "id"):
            meta = asset.metadata or {}
            if meta.get("unclear"):
                continue
            g = str(meta.get("capture_group") or f"sha-{asset.sha256[:12]}")
            if g not in seen:
                seen.add(g)
                groups.append(g)

    if len(groups) < 4:
        raise LifecycleError(
            "Need at least 4 distinct package groups (excluding unclear photos) to create train, val, test, and untouched final holdout splits.",
            409,
        )

    # Deterministic order from seed + group key
    ordered = sorted(groups, key=lambda g: hashlib.sha256(f"{seed}:{g}".encode()).hexdigest())
    n = len(ordered)
    holdout_n = max(1, round(n * 0.15))
    test_n = max(1, round(n * 0.15))
    val_n = max(1, round(n * 0.15))
    train_n = n - holdout_n - test_n - val_n
    if train_n < 1:
        train_n = 1
        holdout_n = max(1, min(holdout_n, n - 3))
        test_n = 1
        val_n = max(1, n - train_n - holdout_n - test_n)

    assignments: dict[str, str] = {}
    idx = 0
    for g in ordered[idx : idx + holdout_n]:
        assignments[g] = "final_holdout"
    idx += holdout_n
    for g in ordered[idx : idx + test_n]:
        assignments[g] = "test"
    idx += test_n
    for g in ordered[idx : idx + val_n]:
        assignments[g] = "val"
    idx += val_n
    for g in ordered[idx:]:
        assignments[g] = "train"

    # Persist split assignment on SharedPhotoBatch and on each project's assets metadata
    batch = SharedPhotoBatch.objects.create(
        workflow=workflow,
        name=f"Coordinated split (seed {seed})",
        source="coordinated_split",
        permission_to_use=True,
        split_seed=int(seed),
        group_splits=assignments,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
    for project in projects:
        for asset in project.assets.all():
            meta = dict(asset.metadata or {})
            if meta.get("unclear"):
                continue
            g = str(meta.get("capture_group") or f"sha-{asset.sha256[:12]}")
            if g in assignments:
                meta["coordinated_split"] = assignments[g]
                meta["coordinated_split_seed"] = int(seed)
                asset.metadata = meta
                asset.save(update_fields=("metadata",))

    counts = {s: sum(1 for v in assignments.values() if v == s) for s in ("train", "val", "test", "final_holdout")}
    return {
        "batch_id": str(batch.id),
        "seed": int(seed),
        "group_count": len(assignments),
        "split_counts": counts,
        "group_splits": assignments,
    }


def orchestrate_combined_teach(workflow: CombinedWorkflow, user, *, backend_name: str | None = None) -> dict[str, Any]:
    """B04: Freeze each new tool's reviewed examples as an immutable DatasetVersion and start
    only the necessary TrainingRuns. Reused approved tools skip training. Double-clicking
    returns the existing active run; retrying preserves the successful sibling."""
    require_workflow_permission(user, workflow, permissions.TRAIN)
    results: list[dict[str, Any]] = []

    for slot in workflow.slots or []:
        slot_key = slot["slot_key"]
        title = slot["title"]
        if slot.get("mode") == "reuse" and slot.get("app_id"):
            app = InferenceApp.objects.select_related("model_version").filter(id=slot["app_id"]).first()
            if app and app.model_version.stage == ModelVersion.APPROVED:
                results.append(
                    {
                        "slot_key": slot_key,
                        "title": title,
                        "status": "reused_approved",
                        "skipped_training": True,
                        "app_id": str(app.id),
                        "model_version_id": str(app.model_version_id),
                    }
                )
                continue

        if not slot.get("project_id"):
            results.append({"slot_key": slot_key, "title": title, "status": "not_configured", "error": "No project linked."})
            continue

        project = Project.objects.get(id=slot["project_id"])
        # Already has an active run? Return it idempotently (no duplicate run on double-click!)
        active_run = project.training_runs.filter(status__in=TrainingRun.ACTIVE_STATUSES).first()
        if active_run is not None:
            results.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": active_run.status,
                    "run_id": str(active_run.id),
                    "idempotent_reuse": True,
                }
            )
            continue

        # Already has a succeeded run on the latest dataset? Preserve the successful sibling!
        latest_run = project.training_runs.order_by("-created_at").first()
        latest_ds = project.dataset_versions.order_by("-version").first()
        if latest_run and latest_run.status == TrainingRun.SUCCEEDED and latest_ds and latest_run.dataset_version_id == latest_ds.id:
            results.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": "succeeded",
                    "run_id": str(latest_run.id),
                    "preserved_sibling": True,
                }
            )
            continue

        # Freeze reviewed examples as an immutable DatasetVersion (excluding unclear & final_holdout!)
        try:
            from .datasets import splits as dataset_splits

            analysis = dataset_service.analyse(project, dataset_splits.SplitConfig(seed=42))
            ds = dataset_service.create_version(analysis, user)
        except Exception as exc:  # noqa: BLE001
            results.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": "blocked",
                    "error": str(getattr(exc, "message", None) or exc),
                }
            )
            continue

        try:
            run = training_lifecycle.start_run(
                project,
                user,
                backend_name=backend_name,
                dataset_version=ds,
            )
            results.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": run.status,
                    "dataset_version_id": str(ds.id),
                    "run_id": str(run.id),
                }
            )
        except LifecycleError as exc:
            results.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": "blocked",
                    "dataset_version_id": str(ds.id),
                    "error": exc.message,
                }
            )

    return {"workflow_id": str(workflow.id), "slots": results}


def workflow_slot_results(workflow: CombinedWorkflow, user) -> dict[str, Any]:
    """B05: Plain-language results and approval gate status for each slot in a combined workflow."""
    from .training import report as training_report

    require_workflow_permission(user, workflow, permissions.VIEW)
    slots_out: list[dict[str, Any]] = []
    for slot in workflow.slots or []:
        slot_key = slot["slot_key"]
        title = slot["title"]
        pid = slot.get("project_id")
        if not pid:
            slots_out.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "status": "not_configured",
                    "headline": "Not configured yet.",
                    "approval_pending": False,
                    "approved": False,
                }
            )
            continue
        project = Project.objects.filter(id=pid).first()
        if project is None:
            continue
        latest_model = project.model_versions.order_by("-version").first()
        if latest_model is None:
            slots_out.append(
                {
                    "slot_key": slot_key,
                    "title": title,
                    "project_id": str(project.id),
                    "status": "no_model",
                    "headline": "Too few examples to tell — teach this tool first.",
                    "approval_pending": False,
                    "approved": False,
                }
            )
            continue
        plain = training_report.plain_results(latest_model.evaluation or {})
        overall = plain.get("overall") or {}
        inadequate = overall.get("verdict") == "cannot_tell" or not plain.get("evaluated")
        headline = "Too few examples to tell" if inadequate else (overall.get("headline") or "Evaluation ready")
        approval_pending = latest_model.stage in (ModelVersion.CANDIDATE, ModelVersion.STAGED)
        approved = latest_model.stage == ModelVersion.APPROVED
        slots_out.append(
            {
                "slot_key": slot_key,
                "title": title,
                "project_id": str(project.id),
                "model_id": str(latest_model.id),
                "model_version": latest_model.version,
                "stage": latest_model.stage,
                "approved": approved,
                "approval_pending": approval_pending,
                "approval_notice": (
                    "Training finished — explicit approval is still pending before this tool can be used."
                    if approval_pending
                    else ("Approved for use." if approved else f"Model is {latest_model.stage}.")
                ),
                "can_approve": permissions.can(user, permissions.APPROVE, project),
                "headline": headline,
                "inadequate_evidence": inadequate,
                "plain_results": plain,
                "found": overall.get("found"),
                "of": overall.get("of"),
                "wrong_boxes": overall.get("wrong_boxes"),
            }
        )
    return {
        "workflow_id": str(workflow.id),
        "all_approved": bool(slots_out) and all(s.get("approved") for s in slots_out),
        "slots": slots_out,
    }


def create_sample_package_project(user) -> dict[str, Any]:
    """B06: Create a clearly marked labelled sample project without mixing sample data into real work."""
    if not permissions.can(user, permissions.LABEL):
        raise LifecycleError(permissions.denial_message(permissions.role_of(user), permissions.LABEL), 403)

    project = Project.objects.create(
        name="[Sample] Package Damage Demo",
        modality="image",
        recipe="vision-detection",
        task="Sample labelled package photos (demo data — kept separate from real projects).",
        labels=["dent", "tear"],
    )
    created_assets = []
    for idx in range(4):
        img = Image.new("RGB", (320, 240), (210, 185, 150))
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, 280, 200], outline=(120, 85, 50), width=4)
        if idx < 2:
            draw.rectangle([90, 80, 170, 150], fill=(160, 60, 50))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        raw = buf.getvalue()
        key = f"projects/{project.id}/assets/{uuid.uuid4().hex}.png"
        saved_key = default_storage.save(key, ContentFile(raw))
        asset = Asset.objects.create(
            project=project,
            filename=f"sample_package_{idx + 1}.png",
            storage_key=saved_key,
            content_type="image/png",
            sha256=hashlib.sha256(raw).hexdigest(),
            size_bytes=len(raw),
            width=320,
            height=240,
            metadata={
                "sample_data": True,
                "source": "built_in_sample",
                "permission_to_use": True,
                "capture_group": f"sample-pkg-{idx + 1}",
                **({"verified_negative": True, "verified_negative_by": f"u{user.pk}"} if idx >= 2 else {}),
            },
        )
        if idx < 2:
            BoxAnnotation.objects.create(
                asset=asset,
                label="dent" if idx == 0 else "tear",
                x=90 / 320,
                y=80 / 240,
                width=80 / 320,
                height=70 / 240,
                origin=BoxAnnotation.ORIGIN_MANUAL,
                status=BoxAnnotation.STATUS_ACCEPTED,
                created_by=user if getattr(user, "is_authenticated", False) else None,
            )
        created_assets.append(str(asset.id))

    return {
        "project": {"id": str(project.id), "name": project.name, "recipe": project.recipe, "sample_data": True},
        "asset_count": len(created_assets),
    }


# -- Serializers -----------------------------------------------------------------------------


def serialize_workflow(workflow: CombinedWorkflow) -> dict[str, Any]:
    active = workflow.active_version
    latest = workflow.versions.order_by("-version").first()
    bindings_valid, binding_problems = (True, [])
    if active is not None:
        bindings_valid, binding_problems = validate_version_bindings_current(active)
    return {
        "id": str(workflow.id),
        "name": workflow.name,
        "slug": workflow.slug,
        "template_key": workflow.template_key,
        "status": workflow.status,
        "revision": workflow.revision,
        "slots": workflow.slots,
        "rule_config": workflow.rule_config,
        "layout_config": workflow.layout_config,
        "active_version": serialize_version(active) if active else None,
        "latest_version": serialize_version(latest) if latest else None,
        "bindings_valid": bindings_valid,
        "binding_problems": binding_problems,
        "updated_at": workflow.updated_at.isoformat(),
        "created_at": workflow.created_at.isoformat(),
    }


def serialize_version(version: WorkflowVersion) -> dict[str, Any]:
    has_passed_test = CaseRun.objects.filter(
        workflow_id=version.workflow_id,
        workflow_version=version,
        is_test_run=True,
        status=CaseRun.COMPLETED,
    ).exists()
    return {
        "id": str(version.id),
        "version": version.version,
        "version_sha256": version.version_sha256,
        "bindings": version.bindings_snapshot,
        "rule": version.rule_snapshot,
        "layout": version.layout_snapshot,
        "test_passed": has_passed_test,
        "created_at": version.created_at.isoformat(),
    }


def serialize_case(case: CaseRun, *, include_history: bool = True) -> dict[str, Any]:
    steps_data = []
    for step in case.steps.select_related("observation").order_by("created_at", "id"):
        obs = step.observation
        binding = step.binding_snapshot or {}
        preds = []
        if obs and step.status == CaseStep.SUCCEEDED:
            threshold = float(binding.get("confidence_threshold", 0.5))
            allowed = set(binding.get("displayed_labels") or [])
            preds = [
                p
                for p in (obs.predictions or [])
                if p.get("label") in allowed and float(p.get("score", 0.0)) >= threshold
            ]
        steps_data.append(
            {
                "id": str(step.id),
                "slot_key": step.slot_key,
                "title": binding.get("title") or step.slot_key,
                "check_kind": binding.get("check_kind"),
                "project_id": str(step.project_id),
                "app_id": str(step.app_id),
                "model_version_id": str(step.model_version_id),
                "observation_id": str(step.observation_id) if step.observation_id else None,
                "status": step.status,
                "outcome": step.outcome,
                "reason_code": step.reason_code,
                "reason_text": step.reason_text,
                "retry_count": step.retry_count,
                "error": step.error,
                "predictions": preds,
            }
        )

    data = {
        "id": str(case.id),
        "workflow_id": str(case.workflow_id),
        "workflow_slug": case.workflow.slug,
        "workflow_name": case.workflow.name,
        "workflow_version_id": str(case.workflow_version_id),
        "workflow_version_number": case.workflow_version.version,
        "is_test_run": case.is_test_run,
        "status": case.status,
        "input_usable": case.input_usable,
        "view_confirmed": case.view_confirmed,
        "filename": case.filename,
        "image_sha256": case.image_sha256,
        "image_url": f"/api/workflows/{case.workflow_id}/cases/{case.id}/image" if case.image_key else None,
        "width": case.width,
        "height": case.height,
        "recommendation": case.recommendation,
        "recommendation_label": (case.decision_snapshot or {}).get("recommendation_label", case.recommendation),
        "reason_codes": case.reason_codes,
        "summary_text": case.summary_text,
        "decision_snapshot": case.decision_snapshot,
        "review_status": case.review_status,
        "review_revision": case.review_revision,
        "claimed_by": f"u{case.claimed_by_id}" if case.claimed_by_id else None,
        "claimed_at": case.claimed_at.isoformat() if case.claimed_at else None,
        "resolved_outcome": case.resolved_outcome,
        "resolved_at": case.resolved_at.isoformat() if case.resolved_at else None,
        "steps": steps_data,
        "created_at": case.created_at.isoformat(),
        "finished_at": case.finished_at.isoformat() if case.finished_at else None,
    }
    if include_history:
        data["reviews"] = [
            {
                "id": str(r.id),
                "action": r.action,
                "outcome": r.outcome,
                "note": r.note,
                "metadata": r.metadata,
                "actor": f"u{r.actor_id_snapshot}" if r.actor_id_snapshot else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in case.reviews.all()
        ]
    return data
