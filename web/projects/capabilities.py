"""Server-derived capability truth for every registered task recipe (Master Task A02).

Combines the task-recipe registry, modality/annotation plugins, training backend availability,
worker heartbeats, and the caller's role into one authoritative response so the Home,
Discovery/Builder, and Console UIs never guess status in the browser.
"""

from __future__ import annotations

from typing import Any

from . import permissions, training
from .modalities import get_annotation_plugin, get_plugin
from .tasks import recipes as all_recipes
from .training.lifecycle import (
    INFERENCE_WORKER_KEY,
    WORKER_KEY,
    backend_runnable,
    worker_status,
)
from .training_views import NON_TRAINING_RECIPES, RECIPE_DEFAULT_BACKENDS

#: Recipes that currently have a verified new-input runtime check screen / endpoint.
RUNTIME_SUPPORTED_RECIPES = frozenset(
    {
        "vision-detection",
        "handwriting-ocr",
        "audio-classification",
        "text-classification",
        "tabular-prediction",
    }
)

#: Recipes that can participate in a combined multi-tool workflow (P0 photo + P1 mixed photo+tabular).
COMBINE_SUPPORTED_RECIPES = frozenset({"vision-detection", "tabular-prediction", "audio-classification", "text-classification"})

#: Plain-language counting units per recipe so the UI counts photos, clips, messages, or rows.
RECIPE_UNITS: dict[str, tuple[str, str]] = {
    "vision-detection": ("photo", "photos"),
    "audio-classification": ("sound clip", "sound clips"),
    "text-classification": ("message", "messages"),
    "tabular-prediction": ("row", "rows"),
    "handwriting-ocr": ("page", "pages"),
    "signal-classification": ("series", "series"),
    "document-fields": ("record", "records"),
}


def _backend_for_recipe(recipe_key: str) -> str | None:
    if recipe_key in NON_TRAINING_RECIPES:
        return None
    if recipe_key in RECIPE_DEFAULT_BACKENDS:
        return RECIPE_DEFAULT_BACKENDS[recipe_key]
    return training.training_settings()["DEFAULT_BACKEND"]


def _stage_entry(allowed: bool, state: str, reason: str, **extra: Any) -> dict[str, Any]:
    return {"allowed": bool(allowed), "state": state, "reason": reason, **extra}


def recipe_capability(user, recipe, *, train_worker: dict[str, Any] | None = None, infer_worker: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compute independent import, label, train, evaluate, run, and combine states for one recipe."""
    train_worker = train_worker if train_worker is not None else worker_status(WORKER_KEY)
    infer_worker = infer_worker if infer_worker is not None else worker_status(INFERENCE_WORKER_KEY)

    can_view = permissions.can(user, permissions.VIEW)
    can_label = permissions.can(user, permissions.LABEL)
    can_train = permissions.can(user, permissions.TRAIN)
    can_approve = permissions.can(user, permissions.APPROVE)

    modality_plugin = get_plugin(recipe.modality)
    annotation_plugin = get_annotation_plugin(recipe.annotation_kind)
    has_plugin = bool(modality_plugin is not None and (annotation_plugin is not None or recipe.modality == "image"))
    is_rule_only = recipe.key in NON_TRAINING_RECIPES

    # 1. Import
    if not recipe.available:
        import_state = _stage_entry(False, "coming_soon", "This task is on the roadmap and not available yet.")
    elif not has_plugin:
        import_state = _stage_entry(False, "unavailable", f"No input plugin is registered for {recipe.modality}.")
    elif not can_label:
        import_state = _stage_entry(False, "role_required", "Ask an administrator for the Labeler role to add examples.")
    else:
        import_state = _stage_entry(True, "ready", "Ready to add examples.")

    # 2. Label
    if not recipe.available:
        label_state = _stage_entry(False, "coming_soon", "This task is not available yet.")
    elif not has_plugin:
        label_state = _stage_entry(False, "unavailable", "No labelling plugin is installed for this task.")
    elif not can_label:
        label_state = _stage_entry(False, "role_required", "Ask an administrator for the Labeler role to review or label examples.")
    else:
        label_state = _stage_entry(True, "ready", "Ready to label and review examples.")

    # 3. Train
    backend_name = _backend_for_recipe(recipe.key)
    if not recipe.available:
        train_state = _stage_entry(False, "coming_soon", "Training is not available yet.", backend=None, worker_online=train_worker["online"])
    elif is_rule_only:
        train_state = _stage_entry(
            False,
            "rule_only",
            "Rule-based validation only — no model training is needed. Use Validate fields instead.",
            backend=None,
            worker_online=train_worker["online"],
        )
    else:
        ok, avail = backend_runnable(backend_name, WORKER_KEY)
        if not ok:
            reason = (avail.get("message") or f"Backend {backend_name!r} is missing required packages.").strip()
            how = (avail.get("how_to_enable") or "").strip()
            train_state = _stage_entry(
                False,
                "missing_dependency",
                f"{reason} {how}".strip(),
                backend=backend_name,
                worker_online=train_worker["online"],
                available_in_web=avail.get("available_in_web_process", False),
            )
        elif not can_train:
            train_state = _stage_entry(
                False,
                "role_required",
                "Ask an administrator for the Trainer role to teach a model.",
                backend=backend_name,
                worker_online=train_worker["online"],
                available_in_web=avail.get("available_in_web_process", False),
            )
        elif not train_worker["online"]:
            train_state = _stage_entry(
                True,
                "worker_offline",
                "Can queue a teaching run, but no training worker is online yet. It will start when a worker connects.",
                backend=backend_name,
                worker_online=False,
                available_in_web=avail.get("available_in_web_process", False),
            )
        else:
            train_state = _stage_entry(
                True,
                "ready",
                f"Ready to teach using {backend_name}.",
                backend=backend_name,
                worker_online=True,
                available_in_web=avail.get("available_in_web_process", False),
            )

    # 4. Evaluate
    if not recipe.available:
        eval_state = _stage_entry(False, "coming_soon", "Evaluation is not available yet.")
    elif is_rule_only:
        eval_state = _stage_entry(
            can_view,
            "ready" if can_view else "role_required",
            "Compare two saved versions field by field." if can_view else "Sign in to view validation comparisons.",
        )
    elif train_state["state"] == "missing_dependency":
        eval_state = _stage_entry(False, "missing_dependency", "Install the training backend before evaluating models.")
    else:
        eval_state = _stage_entry(
            can_view,
            "ready" if can_view else "role_required",
            "Evaluates on held-out examples after teaching finishes.",
        )

    # 5. Run (new-input check screen)
    if not recipe.available:
        run_state = _stage_entry(False, "coming_soon", "Not available yet.", worker_online=infer_worker["online"])
    elif is_rule_only:
        run_state = _stage_entry(
            can_label,
            "rule_only" if can_label else "role_required",
            "Validate fields directly on uploaded tables.",
            worker_online=infer_worker["online"],
        )
    elif recipe.key not in RUNTIME_SUPPORTED_RECIPES:
        run_state = _stage_entry(
            False,
            "training_only",
            "Training only: you can train and evaluate models, but the live new-input check screen is not verified yet.",
            worker_online=infer_worker["online"],
        )
    elif not can_label:
        run_state = _stage_entry(
            False,
            "role_required",
            "Ask an administrator for the Labeler role to run checks.",
            worker_online=infer_worker["online"],
        )
    elif not infer_worker["online"]:
        run_state = _stage_entry(
            True,
            "worker_offline",
            "Check screens can accept photos, but no inference worker is online yet.",
            worker_online=False,
        )
    else:
        run_state = _stage_entry(
            True,
            "ready",
            "Ready to run on new photos once a model is approved.",
            worker_online=True,
        )

    # 6. Combine (multi-tool workflow)
    if recipe.key in COMBINE_SUPPORTED_RECIPES and recipe.available:
        combine_state = _stage_entry(
            can_label,
            "ready" if can_label else "role_required",
            "Can be combined with a second photo tool in one check workflow."
            if can_label
            else "Ask an administrator for the Labeler role to build a combined workflow.",
        )
    else:
        combine_state = _stage_entry(
            False,
            "unsupported",
            "Combined workflows currently support photo object/defect tools first.",
        )

    # Next allowed action & plain explanation
    if not recipe.available:
        next_action = {"label": "Coming soon", "action": "none", "href": None}
        explanation = "Planned on the roadmap; not available in this build."
    elif is_rule_only:
        next_action = {"label": "Validate fields", "action": "validate", "href": f"/detectors?recipe={recipe.key}"}
        explanation = "Rule-based table validation and version comparison (no model training)."
    elif not can_label:
        next_action = {"label": "View projects", "action": "view", "href": f"/detectors?recipe={recipe.key}"}
        explanation = "Your role can view projects and results, but cannot add examples or teach models."
    elif train_state["state"] == "missing_dependency":
        next_action = {"label": "Add examples", "action": "import", "href": f"/detectors?recipe={recipe.key}"}
        explanation = f"You can collect and label examples now, but teaching needs {backend_name} dependencies."
    elif run_state["state"] == "training_only":
        next_action = {"label": "Create project", "action": "create", "href": f"/detectors?recipe={recipe.key}"}
        explanation = "Training and evaluation are available; live new-input check screen is training-only."
    elif not train_worker["online"]:
        next_action = {"label": "Create a tool", "action": "create", "href": "/workflows/builder" if recipe.key == "vision-detection" else f"/detectors?recipe={recipe.key}"}
        explanation = "Ready to add examples and queue teaching (start a training worker to run jobs)."
    else:
        next_action = {
            "label": "Create a tool" if recipe.key == "vision-detection" else "Start project",
            "action": "create",
            "href": "/workflows/builder" if recipe.key == "vision-detection" else f"/detectors?recipe={recipe.key}",
        }
        explanation = "Ready to add examples, teach, test, and run checks."

    singular, plural = RECIPE_UNITS.get(recipe.key, ("item", "items"))
    return {
        "key": recipe.key,
        "title": recipe.title,
        "modality": recipe.modality,
        "summary": recipe.summary,
        "annotation_kind": recipe.annotation_kind,
        "available": recipe.available,
        "rule_only": is_rule_only,
        "unit": {"singular": singular, "plural": plural},
        "stages": {
            "import": import_state,
            "label": label_state,
            "train": train_state,
            "evaluate": eval_state,
            "run": run_state,
            "combine": combine_state,
        },
        "explanation": explanation,
        "next_action": next_action,
        "permissions": {
            "can_view": can_view,
            "can_label": can_label,
            "can_train": can_train,
            "can_approve": can_approve,
        },
    }


def build_capabilities_payload(user) -> dict[str, Any]:
    """Full server-derived capability snapshot for GET /api/capabilities."""
    train_worker = worker_status(WORKER_KEY)
    infer_worker = worker_status(INFERENCE_WORKER_KEY)
    recipe_list = [
        recipe_capability(user, r, train_worker=train_worker, infer_worker=infer_worker)
        for r in all_recipes().values()
    ]
    # Include pending combined-workflow review count when the table exists.
    pending_reviews = 0
    try:
        from .models import CaseRun

        pending_reviews = CaseRun.objects.filter(review_status=CaseRun.REVIEW_PENDING).count()
    except Exception:  # noqa: BLE001 - safe before migration or in partial test setups
        pending_reviews = 0

    return {
        "schema_version": "1.0",
        "role": permissions.describe(user),
        "workers": {
            "training": {
                "online": train_worker["online"],
                "loading": train_worker["loading"],
                "last_heartbeat_at": train_worker["last_heartbeat_at"],
            },
            "inference": {
                "online": infer_worker["online"],
                "loading": infer_worker["loading"],
                "last_heartbeat_at": infer_worker["last_heartbeat_at"],
            },
        },
        "combined_workflows_supported": True,
        "pending_review_count": pending_reviews,
        "recipes": recipe_list,
        "by_key": {item["key"]: item for item in recipe_list},
    }


def check_write_capability(user, recipe_key: str, stage: str) -> tuple[bool, str]:
    """Recheck capability on write endpoints; returns (allowed, reason)."""
    recipe = all_recipes().get(recipe_key)
    if recipe is None:
        return False, f"Unknown task recipe {recipe_key!r}."
    cap = recipe_capability(user, recipe)
    entry = cap["stages"].get(stage)
    if entry is None:
        return False, f"Unknown stage {stage!r}."
    return bool(entry["allowed"]), str(entry["reason"])
