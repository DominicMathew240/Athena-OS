"""Server-side combined decision rule for two-tool photo workflows (Master Task C05 & Section 5).

Shared by checkscreen preview, combined test runs, and operator runs.
Scores from different tasks are NEVER averaged. Every outcome carries explicit reason codes
and human-readable explanations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

OUTCOME_CLEAR = "clear"
OUTCOME_CONCERN = "concern"
OUTCOME_UNKNOWN = "unknown"

REC_CHECKING = "checking"
REC_NO_ISSUE = "no_issue_flagged"
REC_NEEDS_REVIEW = "needs_review"
REC_TWO_CONCERNS = "two_concerns_flagged"

CHECK_PRESENCE_CONCERN = "presence_concern"  # e.g. Damage check: detections above threshold -> concern
CHECK_ABSENCE_CONCERN = "absence_concern"    # e.g. Label check: detections above threshold -> clear; absence needs confirmed view

ALLOWED_CHECK_KINDS = frozenset({CHECK_PRESENCE_CONCERN, CHECK_ABSENCE_CONCERN})


@dataclass(frozen=True)
class StepEvaluation:
    slot_key: str
    title: str
    check_kind: str
    status: str
    outcome: str
    reason_code: str
    reason_text: str
    matched_labels: tuple[str, ...]
    detection_count: int


def evaluate_step_output(
    *,
    slot_key: str,
    title: str,
    check_kind: str,
    status: str,
    predictions: list[dict[str, Any]],
    displayed_labels: list[str],
    confidence_threshold: float,
    view_confirmed: bool = True,
    absence_rule_validated: bool = True,
) -> StepEvaluation:
    """Evaluate one child tool's observation against its own pinned threshold and rule."""
    if status in ("queued", "running"):
        return StepEvaluation(
            slot_key=slot_key,
            title=title,
            check_kind=check_kind,
            status=status,
            outcome=OUTCOME_UNKNOWN,
            reason_code="step_in_progress",
            reason_text=f"{title} is still running.",
            matched_labels=(),
            detection_count=0,
        )

    if status != "succeeded":
        reason_map = {
            "failed": ("step_failed", f"{title} could not finish. Retry or request a new photo."),
            "timed_out": ("step_timed_out", f"{title} timed out before finishing."),
            "stale": ("step_stale", f"{title} used an outdated or invalid model binding."),
        }
        code, text = reason_map.get(status, ("step_incomplete", f"{title} did not complete."))
        return StepEvaluation(
            slot_key=slot_key,
            title=title,
            check_kind=check_kind,
            status=status,
            outcome=OUTCOME_UNKNOWN,
            reason_code=code,
            reason_text=text,
            matched_labels=(),
            detection_count=0,
        )

    allowed_labels = set(displayed_labels or [])
    matched = [
        p
        for p in (predictions or [])
        if p.get("label") in allowed_labels and float(p.get("score", 0.0)) >= float(confidence_threshold)
    ]
    unique_labels = tuple(dict.fromkeys(str(p["label"]) for p in matched))

    if check_kind == CHECK_ABSENCE_CONCERN:
        if matched:
            return StepEvaluation(
                slot_key=slot_key,
                title=title,
                check_kind=check_kind,
                status=status,
                outcome=OUTCOME_CLEAR,
                reason_code="label_visible",
                reason_text="The label is visible.",
                matched_labels=unique_labels,
                detection_count=len(matched),
            )
        # Section 5: An empty detection list alone cannot establish a missing label.
        # Require a verified view and validated absence rule, otherwise return unknown.
        if view_confirmed and absence_rule_validated:
            return StepEvaluation(
                slot_key=slot_key,
                title=title,
                check_kind=check_kind,
                status=status,
                outcome=OUTCOME_CONCERN,
                reason_code="possible_missing_label",
                reason_text="Possible missing label in a confirmed view.",
                matched_labels=(),
                detection_count=0,
            )
        return StepEvaluation(
            slot_key=slot_key,
            title=title,
            check_kind=check_kind,
            status=status,
            outcome=OUTCOME_UNKNOWN,
            reason_code="view_unconfirmed_for_absence",
            reason_text="No label was detected, and the expected label view is not confirmed.",
            matched_labels=(),
            detection_count=0,
        )

    # Default: presence_concern (e.g. Find damage)
    if matched:
        found_str = ", ".join(unique_labels)
        return StepEvaluation(
            slot_key=slot_key,
            title=title,
            check_kind=check_kind,
            status=status,
            outcome=OUTCOME_CONCERN,
            reason_code="damage_flagged",
            reason_text=f"{title} found {found_str}.",
            matched_labels=unique_labels,
            detection_count=len(matched),
        )
    return StepEvaluation(
        slot_key=slot_key,
        title=title,
        check_kind=check_kind,
        status=status,
        outcome=OUTCOME_CLEAR,
        reason_code="no_damage_flagged",
        reason_text="No damage flagged.",
        matched_labels=(),
        detection_count=0,
    )


def combine_outcomes(
    first: StepEvaluation | None,
    second: StepEvaluation | None,
    *,
    input_usable: bool = True,
    view_confirmed: bool = True,
) -> dict[str, Any]:
    """Apply the Section 5 decision table across all 9 ordered pairs of (clear, concern, unknown).

    Returns a JSON-serializable dict with recommendation, queue_for_review,
    human_confirmation_required, reason_codes, summary_text, and per-step details.
    """
    if not input_usable:
        return {
            "recommendation": REC_NEEDS_REVIEW,
            "recommendation_label": "Needs review",
            "queue_for_review": True,
            "human_confirmation_required": True,
            "reason_codes": ["unusable_input"],
            "summary_text": "No usable photo was provided. Request another photo before deciding.",
            "action_hint": "Request a retake",
            "steps": [],
        }

    steps = [s for s in (first, second) if s is not None]
    step_dicts = [
        {
            "slot_key": s.slot_key,
            "title": s.title,
            "check_kind": s.check_kind,
            "status": s.status,
            "outcome": s.outcome,
            "reason_code": s.reason_code,
            "reason_text": s.reason_text,
            "matched_labels": list(s.matched_labels),
            "detection_count": s.detection_count,
        }
        for s in steps
    ]

    # While work is underway show Checking, with no provisional clearance.
    if len(steps) == 2 and any(s.status in ("queued", "running") for s in steps):
        return {
            "recommendation": REC_CHECKING,
            "recommendation_label": "Checking",
            "queue_for_review": False,
            "human_confirmation_required": True,
            "reason_codes": ["checking_in_progress"],
            "summary_text": "Checking both tools. No provisional clearance is shown while work is underway.",
            "action_hint": "Wait for both checks to finish",
            "steps": step_dicts,
        }

    # Precedence row: missing step, unconfirmed view, or either result unknown/failed/timed out/stale.
    if len(steps) < 2 or not view_confirmed or any(s.outcome == OUTCOME_UNKNOWN for s in steps):
        codes = []
        if len(steps) < 2:
            codes.append("missing_step")
        if not view_confirmed:
            codes.append("view_unconfirmed")
        for s in steps:
            if s.outcome == OUTCOME_UNKNOWN:
                codes.append(s.reason_code)
        incomplete = [s.title for s in steps if s.outcome == OUTCOME_UNKNOWN]
        if not view_confirmed and not incomplete:
            summary = "The package view or expected label area is not confirmed. A person must review this photo."
        elif incomplete:
            summary = f"Incomplete or uncertain result ({', '.join(incomplete)}). Review the photo, retry, or request a retake."
        else:
            summary = "One of the required checks is missing. Review the photo or retry."
        return {
            "recommendation": REC_NEEDS_REVIEW,
            "recommendation_label": "Needs review",
            "queue_for_review": True,
            "human_confirmation_required": True,
            "reason_codes": list(dict.fromkeys(codes or ["uncertain_result"])),
            "summary_text": summary,
            "action_hint": "Review photo, retry, or request retake",
            "steps": step_dicts,
        }

    o1, o2 = steps[0].outcome, steps[1].outcome
    pair_reasons = f"{steps[0].reason_text} {steps[1].reason_text}".strip()
    pair_codes = [steps[0].reason_code, steps[1].reason_code]

    # (clear, clear) -> No issue flagged (still requires human confirmation)
    if o1 == OUTCOME_CLEAR and o2 == OUTCOME_CLEAR:
        return {
            "recommendation": REC_NO_ISSUE,
            "recommendation_label": "No issue flagged",
            "queue_for_review": False,
            "human_confirmation_required": True,
            "reason_codes": pair_codes,
            "summary_text": pair_reasons,
            "action_hint": "Confirm or correct",
            "steps": step_dicts,
        }

    # (concern, concern) -> Two concerns flagged (requires human confirmation)
    if o1 == OUTCOME_CONCERN and o2 == OUTCOME_CONCERN:
        return {
            "recommendation": REC_TWO_CONCERNS,
            "recommendation_label": "Two concerns flagged",
            "queue_for_review": False,
            "human_confirmation_required": True,
            "reason_codes": pair_codes,
            "summary_text": pair_reasons,
            "action_hint": "Confirm both concerns or correct",
            "steps": step_dicts,
        }

    # Mixed: (concern, clear) or (clear, concern) -> Needs review + queue
    return {
        "recommendation": REC_NEEDS_REVIEW,
        "recommendation_label": "Needs review",
        "queue_for_review": True,
        "human_confirmation_required": True,
        "reason_codes": ["mixed_outcome", *pair_codes],
        "summary_text": pair_reasons,
        "action_hint": "Review photo",
        "steps": step_dicts,
    }
