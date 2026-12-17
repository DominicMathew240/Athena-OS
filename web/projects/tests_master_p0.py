"""Comprehensive P0 test suite for the Master Task List (A02–D03, E01)."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from . import combined_decision, combined_service, permissions
from .datasets import service as dataset_service, splits as dataset_splits
from .models import (
    Asset,
    BoxAnnotation,
    CaseReview,
    CaseRun,
    CaseStep,
    CombinedWorkflow,
    DatasetVersion,
    FeedbackImport,
    FeedbackRecord,
    InferenceApp,
    ModelVersion,
    ObservationRecord,
    Project,
    ProjectRole,
    TrainingRun,
    WorkflowVersion,
)
from .training.base import BoxPrediction
from .training.lifecycle import LifecycleError

User = get_user_model()


def _png_bytes(color=(200, 170, 130), size=(64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _png_file(name="pkg.png", color=(200, 170, 130)) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, _png_bytes(color=color), content_type="image/png")


class _StubBackend:
    """Deterministic fake inference backend for combined two-tool tests."""

    def __init__(self, predictions: list[BoxPrediction] | None = None, *, fail: bool = False):
        self._predictions = predictions or []
        self._fail = fail

    def predict(self, artifact, image, options):
        if self._fail:
            raise RuntimeError("Simulated worker crash")
        return list(self._predictions)


def _make_user(username: str, role: str | None = None, *, superuser: bool = False):
    user = User.objects.create_user(username=username, password="pw", is_superuser=superuser)
    if role:
        group, _ = Group.objects.get_or_create(name=permissions.GROUP_NAMES[role])
        user.groups.add(group)
    return user


def _make_approved_photo_tool(name: str, labels: list[str], user, *, artifact_rel_name: str) -> tuple[Project, ModelVersion, InferenceApp]:
    from .training import models_root

    project = Project.objects.create(
        name=name,
        modality="image",
        recipe="vision-detection",
        task=f"Detect {', '.join(labels)}",
        labels=labels,
    )
    ds = DatasetVersion.objects.create(
        project=project,
        version=1,
        manifest={"split_counts": {"train": {"images": 2}, "test": {"images": 1}}},
        manifest_sha256="a" * 64,
        created_by=user,
    )
    run = TrainingRun.objects.create(
        project=project,
        dataset_version=ds,
        dataset_manifest_sha256="a" * 64,
        backend="torchvision-fasterrcnn",
        task="vision-detection",
        annotation_kind="boxes",
        config={},
        config_sha256="b" * 64,
        status=TrainingRun.SUCCEEDED,
        created_by=user,
    )
    raw = f"dummy-model-weights-{artifact_rel_name}".encode()
    full_path = models_root() / artifact_rel_name
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    model = ModelVersion.objects.create(
        project=project,
        training_run=run,
        version=1,
        backend="torchvision-fasterrcnn",
        task="vision-detection",
        label_names=labels,
        artifact_path=f"models/{artifact_rel_name}",
        artifact_sha256=sha,
        artifact_size_bytes=len(raw),
        stage=ModelVersion.APPROVED,
        evaluation={"map_50": 0.9},
    )
    app = InferenceApp.objects.create(
        project=project,
        name=f"{name} Screen",
        slug=f"{name.lower().replace(' ', '-')}-screen",
        model_version=model,
        config={
            "task_title": f"{name} Screen",
            "accepted_inputs": ["image/jpeg", "image/png", "image/webp"],
            "displayed_labels": labels,
            "confidence_threshold": 0.5,
            "status_texts": {
                "clear": "Clear",
                "flagged": "Flagged",
                "needs_review": "Needs review",
            },
            "decision_controls": {"options": ["confirm", "reject", "needs_second_look"], "required_note_on_override": True},
            "human_review_required": True,
            "output": "boxes",
        },
        status=InferenceApp.ACTIVE,
        created_by=user,
    )
    return project, model, app


class DecisionTableTests(TestCase):
    """Master Task C05 & Section 5: Test all 9 ordered pairs of (clear, concern, unknown)."""

    def _ev(self, slot_key: str, outcome: str) -> combined_decision.StepEvaluation:
        return combined_decision.StepEvaluation(
            slot_key=slot_key,
            title=slot_key.title(),
            check_kind=combined_decision.CHECK_PRESENCE_CONCERN if slot_key == "damage" else combined_decision.CHECK_ABSENCE_CONCERN,
            status="succeeded" if outcome != "unknown" else "failed",
            outcome=outcome,
            reason_code=f"{slot_key}_{outcome}",
            reason_text=f"{slot_key} {outcome}.",
            matched_labels=(),
            detection_count=0,
        )

    def test_all_nine_ordered_pairs(self):
        expected = {
            ("clear", "clear"): ("no_issue_flagged", False),
            ("concern", "clear"): ("needs_review", True),
            ("clear", "concern"): ("needs_review", True),
            ("concern", "concern"): ("two_concerns_flagged", False),
            ("unknown", "clear"): ("needs_review", True),
            ("clear", "unknown"): ("needs_review", True),
            ("unknown", "concern"): ("needs_review", True),
            ("concern", "unknown"): ("needs_review", True),
            ("unknown", "unknown"): ("needs_review", True),
        }
        for (o1, o2), (rec, queued) in expected.items():
            with self.subTest(pair=(o1, o2)):
                out = combined_decision.combine_outcomes(self._ev("damage", o1), self._ev("label", o2))
                self.assertEqual(out["recommendation"], rec)
                self.assertEqual(out["queue_for_review"], queued)
                self.assertTrue(out["human_confirmation_required"])

    def test_empty_label_list_requires_confirmed_view_for_absence(self):
        # Empty detection list without confirmed view must return unknown, never missing label
        ev_unconfirmed = combined_decision.evaluate_step_output(
            slot_key="label",
            title="Check for a label",
            check_kind=combined_decision.CHECK_ABSENCE_CONCERN,
            status="succeeded",
            predictions=[],
            displayed_labels=["shipping_label"],
            confidence_threshold=0.5,
            view_confirmed=False,
            absence_rule_validated=True,
        )
        self.assertEqual(ev_unconfirmed.outcome, combined_decision.OUTCOME_UNKNOWN)

        ev_confirmed = combined_decision.evaluate_step_output(
            slot_key="label",
            title="Check for a label",
            check_kind=combined_decision.CHECK_ABSENCE_CONCERN,
            status="succeeded",
            predictions=[],
            displayed_labels=["shipping_label"],
            confidence_threshold=0.5,
            view_confirmed=True,
            absence_rule_validated=True,
        )
        self.assertEqual(ev_confirmed.outcome, combined_decision.OUTCOME_CONCERN)
        self.assertEqual(ev_confirmed.reason_code, "possible_missing_label")

    def test_checking_has_no_provisional_clearance(self):
        s1 = self._ev("damage", "clear")
        s2 = combined_decision.evaluate_step_output(
            slot_key="label",
            title="Check for a label",
            check_kind=combined_decision.CHECK_ABSENCE_CONCERN,
            status="running",
            predictions=[],
            displayed_labels=["shipping_label"],
            confidence_threshold=0.5,
        )
        out = combined_decision.combine_outcomes(s1, s2)
        self.assertEqual(out["recommendation"], "checking")
        self.assertFalse(out["queue_for_review"])


class CapabilitiesAndPagesTests(TestCase):
    """Master Tasks A02, A03, A04, A05, B06."""

    def setUp(self):
        self.approver = _make_user("approver1", permissions.APPROVER)
        self.viewer = _make_user("viewer1", permissions.VIEWER)

    def test_capabilities_api_roles_and_rule_only(self):
        self.client.force_login(self.viewer)
        r_view = self.client.get("/api/capabilities")
        self.assertEqual(r_view.status_code, 200)
        data = r_view.json()
        self.assertIn("vision-detection", data["by_key"])
        self.assertIn("text-classification", data["by_key"])
        self.assertIn("tabular-prediction", data["by_key"])
        self.assertFalse(data["by_key"]["vision-detection"]["stages"]["import"]["allowed"])
        self.assertEqual(data["by_key"]["vision-detection"]["stages"]["import"]["state"], "role_required")
        self.assertTrue(data["by_key"]["document-fields"]["rule_only"])
        self.assertEqual(data["by_key"]["document-fields"]["stages"]["train"]["state"], "rule_only")
        self.assertEqual(data["by_key"]["tabular-prediction"]["stages"]["train"]["backend"], "tabular-sklearn")

        self.client.force_login(self.approver)
        r_app = self.client.get("/api/capabilities")
        self.assertEqual(r_app.status_code, 200)
        d2 = r_app.json()
        self.assertTrue(d2["by_key"]["vision-detection"]["stages"]["import"]["allowed"])
        self.assertTrue(d2["by_key"]["vision-detection"]["stages"]["combine"]["allowed"])
        self.assertTrue(d2["by_key"]["audio-classification"]["stages"]["combine"]["allowed"])
        self.assertFalse(d2["by_key"]["document-fields"]["stages"]["combine"]["allowed"])
        self.assertEqual(d2["by_key"]["audio-classification"]["unit"]["plural"], "sound clips")
        self.assertEqual(d2["by_key"]["tabular-prediction"]["unit"]["plural"], "rows")

    def test_home_defaults_to_photos_includes_text_and_builder_pages_load(self):
        self.client.force_login(self.approver)
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.content.decode()
        self.assertIn('id="home-outcome-tab-vision" aria-selected="true"', html)
        self.assertIn('data-testid="home-outcome-text"', html)
        self.assertIn('data-testid="home-combined-builder-link"', html)

        builder = self.client.get("/workflows/builder")
        self.assertEqual(builder.status_code, 200)
        bhtml = builder.content.decode()
        for stage in ("build", "examples", "teach", "test", "use"):
            self.assertIn(f'data-testid="cw-stage-{stage}"', bhtml)

        rq = self.client.get("/review-queue")
        self.assertEqual(rq.status_code, 200)

    def test_sample_package_project_b06(self):
        self.client.force_login(self.approver)
        res = self.client.post("/api/projects/sample-package", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["project"]["sample_data"])
        self.assertEqual(body["asset_count"], 4)


class CombinedWorkflowEndToEndTests(TestCase):
    """Master Tasks B01–B04, C01–C07, D01–D03."""

    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.approver = _make_user("approver", permissions.APPROVER)
        self.approver2 = _make_user("approver2", permissions.APPROVER)
        self.reviewer1 = _make_user("reviewer1", permissions.LABELER)
        self.reviewer2 = _make_user("reviewer2", permissions.LABELER)

        self.p_dmg, self.m_dmg, self.a_dmg = _make_approved_photo_tool(
            "Damage Detector", ["dent"], self.approver, artifact_rel_name="test_dmg.bin"
        )
        self.p_lbl, self.m_lbl, self.a_lbl = _make_approved_photo_tool(
            "Label Detector", ["shipping_label"], self.approver, artifact_rel_name="test_lbl.bin"
        )

    def _create_reuse_workflow(self) -> CombinedWorkflow:
        slots = [
            {
                "slot_key": "damage",
                "title": "Find damage",
                "mode": "reuse",
                "check_kind": "presence_concern",
                "project_id": str(self.p_dmg.id),
                "app_id": str(self.a_dmg.id),
            },
            {
                "slot_key": "label",
                "title": "Check for a label",
                "mode": "reuse",
                "check_kind": "absence_concern",
                "project_id": str(self.p_lbl.id),
                "app_id": str(self.a_lbl.id),
                "absence_rule_validated": True,
            },
        ]
        return combined_service.create_workflow_draft(self.approver, name="Check a package", slots=slots)

    def test_c01_validation_rejects_duplicate_and_unknown_layout_cards(self):
        # Duplicate project rejected
        with self.assertRaises(LifecycleError):
            combined_service.create_workflow_draft(
                self.approver,
                slots=[
                    {"slot_key": "damage", "title": "A", "mode": "reuse", "project_id": str(self.p_dmg.id), "app_id": str(self.a_dmg.id)},
                    {"slot_key": "label", "title": "B", "mode": "reuse", "project_id": str(self.p_dmg.id), "app_id": str(self.a_dmg.id)},
                ],
            )
        # Hiding required layout card rejected (C06)
        with self.assertRaises(LifecycleError):
            combined_service.validate_layout_config({"title": "X", "card_order": ["photo", "result"]})

    def test_b01_b02_b03_shared_batch_unclear_and_coordinated_splits(self):
        wf = self._create_reuse_workflow()
        bad_file = SimpleUploadedFile("corrupt.png", b"not-an-image", content_type="image/png")
        good_files = [_png_file(f"pkg_{i}.png", color=(100 + i * 20, 120, 140)) for i in range(5)]
        res = combined_service.import_shared_photo_batch(wf, self.approver, [bad_file, *good_files], source="dock_cam")
        self.assertEqual(res["accepted_count"], 5)
        self.assertEqual(res["rejected_count"], 1)
        self.assertEqual(self.p_dmg.assets.count(), 5)
        self.assertEqual(self.p_lbl.assets.count(), 5)

        # Mark one photo as "Can't tell" (unclear) in damage project via API (B02)
        self.client.force_login(self.approver)
        first_asset = self.p_dmg.assets.first()
        r_unc = self.client.post(
            f"/api/projects/{self.p_dmg.id}/assets/{first_asset.id}/unclear",
            data=json.dumps({"unclear": True, "reason": "Too blurry"}),
            content_type="application/json",
        )
        self.assertEqual(r_unc.status_code, 200)
        first_asset.refresh_from_db()
        self.assertTrue(first_asset.metadata.get("unclear"))

        # Add an accepted box to the unclear photo and verify datasets/service excludes it!
        BoxAnnotation.objects.create(
            asset=first_asset, label="dent", x=0.1, y=0.1, width=0.2, height=0.2, status=BoxAnnotation.STATUS_ACCEPTED
        )
        self.assertEqual(dataset_service.accepted_boxes(self.p_dmg).count(), 0)

        # Coordinated splits across both projects reserve final_holdout (B03)
        split_res = combined_service.compute_coordinated_splits(wf, self.approver, seed=42)
        self.assertGreaterEqual(split_res["split_counts"]["final_holdout"], 1)
        self.assertGreaterEqual(split_res["split_counts"]["train"], 1)

        # B04: Reused approved tools skip training
        teach_res = combined_service.orchestrate_combined_teach(wf, self.approver)
        self.assertTrue(all(s["skipped_training"] for s in teach_res["slots"]))

    def test_c02_c03_c04_c07_d01_d02_d03_full_lifecycle(self):
        wf = self._create_reuse_workflow()
        v1 = combined_service.freeze_workflow_version(wf, self.approver)
        self.assertEqual(v1.version, 1)

        # C07: Cannot activate before running a successful combined test
        with self.assertRaises(LifecycleError) as ctx:
            combined_service.activate_workflow_version(wf, v1, self.approver)
        self.assertEqual(ctx.exception.status, 409)

        # Run combined test (mixed outcome: dent found + label visible -> needs_review)
        backends_mixed = {
            "damage": _StubBackend([BoxPrediction(label="dent", score=0.91, x=0.1, y=0.1, width=0.3, height=0.3)]),
            "label": _StubBackend([BoxPrediction(label="shipping_label", score=0.95, x=0.5, y=0.5, width=0.2, height=0.2)]),
        }
        test_case, created = combined_service.submit_case_run(
            wf,
            self.approver,
            _png_file("test.png"),
            version=v1,
            idempotency_key="test-key-1",
            is_test_run=True,
            run_sync=True,
            backend_overrides=backends_mixed,
        )
        self.assertTrue(created)
        self.assertEqual(test_case.recommendation, CaseRun.REC_NEEDS_REVIEW)
        self.assertEqual(test_case.review_status, CaseRun.REVIEW_PENDING)
        # Idempotency check (C04)
        dup_case, created2 = combined_service.submit_case_run(
            wf, self.approver, _png_file("test.png"), version=v1, idempotency_key="test-key-1", is_test_run=True
        )
        self.assertFalse(created2)
        self.assertEqual(dup_case.id, test_case.id)

        # C03: Second-person approval setting enforced on activation
        with override_settings(ATHENA_APPROVAL_REQUIRES_SECOND_PERSON=True):
            with self.assertRaises(LifecycleError) as ctx2:
                combined_service.activate_workflow_version(wf, v1, self.approver)
            self.assertEqual(ctx2.exception.status, 403)
            wf = combined_service.activate_workflow_version(wf, v1, self.approver2, note="Approved by second person")
        self.assertEqual(wf.status, CombinedWorkflow.ACTIVE)

        # C03: Cross-project permission denial when lowered to viewer on ONE child project
        ProjectRole.objects.create(project=self.p_lbl, user=self.reviewer1, role=permissions.VIEWER)
        with self.assertRaises(LifecycleError) as perm_err:
            combined_service.submit_case_run(wf, self.reviewer1, _png_file("op.png"))
        self.assertEqual(perm_err.exception.status, 403)
        ProjectRole.objects.filter(project=self.p_lbl, user=self.reviewer1).delete()

        # Operator run with one failed branch -> needs_review -> retry preserves successful sibling (C04)
        partial_case, _ = combined_service.submit_case_run(
            wf,
            self.reviewer1,
            _png_file("op2.png"),
            run_sync=True,
            backend_overrides={
                "damage": _StubBackend([]),
                "label": _StubBackend(fail=True),
            },
        )
        self.assertEqual(partial_case.recommendation, CaseRun.REC_NEEDS_REVIEW)
        self.assertEqual(partial_case.review_status, CaseRun.REVIEW_PENDING)
        # Retry only the failed label branch
        retried = combined_service.retry_failed_step(
            partial_case,
            "label",
            self.reviewer1,
            run_sync=True,
            backend=_StubBackend([BoxPrediction(label="shipping_label", score=0.9, x=0.2, y=0.2, width=0.2, height=0.2)]),
        )
        self.assertEqual(retried.recommendation, CaseRun.REC_NO_ISSUE)

        # D01: Optimistic concurrency when two reviewers act simultaneously + append-only history
        claimed = combined_service.review_case_action(
            test_case, self.reviewer1, action="claim", expected_revision=test_case.review_revision
        )
        with self.assertRaises(LifecycleError) as conflict:
            combined_service.review_case_action(
                test_case, self.reviewer2, action="claim", expected_revision=test_case.review_revision
            )
        self.assertEqual(conflict.exception.status, 409)

        resolved = combined_service.review_case_action(
            claimed, self.reviewer1, action="confirm", expected_revision=claimed.review_revision, note="Confirmed dent, holding package"
        )
        self.assertEqual(resolved.review_status, CaseRun.REVIEW_RESOLVED)
        self.assertGreaterEqual(resolved.reviews.count(), 3)

        # C04: Late response cannot rewrite a resolved case
        late_check = combined_service.recompute_case_run(resolved)
        self.assertEqual(late_check.review_status, CaseRun.REVIEW_RESOLVED)
        self.assertEqual(late_check.resolved_outcome, "confirmed")

        # D02: Per-tool feedback routes ONLY to the affected project idempotently
        fb1 = combined_service.record_case_tool_feedback(
            resolved, self.reviewer1, slot_key="damage", verdict="false_alarm", note="Shadow not dent", send_to_project=True
        )
        self.assertEqual(fb1["project_id"], str(self.p_dmg.id))
        self.assertEqual(FeedbackRecord.objects.filter(observation__app=self.a_dmg).count(), 1)
        self.assertEqual(FeedbackRecord.objects.filter(observation__app=self.a_lbl).count(), 0)
        self.assertEqual(FeedbackImport.objects.filter(project=self.p_dmg).count(), 1)
        self.assertEqual(FeedbackImport.objects.filter(project=self.p_lbl).count(), 0)
        # Repeat feedback stays idempotent on FeedbackImport
        combined_service.record_case_tool_feedback(
            resolved, self.reviewer1, slot_key="damage", verdict="false_alarm", note="Repeat", send_to_project=True
        )
        self.assertEqual(FeedbackImport.objects.filter(project=self.p_dmg).count(), 1)

        # C07 + D03: Retiring a pinned model blocks new operator runs and rollback until restored
        ModelVersion.objects.filter(pk=self.m_dmg.pk).update(stage=ModelVersion.RETIRED)
        with self.assertRaises(LifecycleError) as invalid_err:
            combined_service.submit_case_run(wf, self.reviewer1, _png_file("after_retire.png"))
        self.assertEqual(invalid_err.exception.status, 409)
        wf.refresh_from_db()
        self.assertEqual(wf.status, CombinedWorkflow.NEEDS_RETEST)

        with self.assertRaises(LifecycleError) as rb_blocked:
            combined_service.rollback_workflow_version(wf, v1, self.approver, note="Try rollback while retired")
        self.assertEqual(rb_blocked.exception.status, 409)

        # Restore model to APPROVED -> rollback succeeds & historical evidence survives!
        ModelVersion.objects.filter(pk=self.m_dmg.pk).update(stage=ModelVersion.APPROVED)
        wf_restored = combined_service.rollback_workflow_version(wf, v1, self.approver, note="Model restored, rolling back")
        self.assertEqual(wf_restored.status, CombinedWorkflow.ACTIVE)
        self.assertTrue(CaseRun.objects.filter(pk=resolved.pk).exists())
        self.assertGreaterEqual(CaseReview.objects.filter(case_run=resolved).count(), 3)

    def test_unusable_input_creates_review_record_and_timeout_queues_case(self):
        wf = self._create_reuse_workflow()
        v1 = combined_service.freeze_workflow_version(wf, self.approver)
        # Unusable file -> needs_review + CaseReview(queued)
        bad_case, _ = combined_service.submit_case_run(
            wf, self.approver, SimpleUploadedFile("bad.txt", b"not-a-photo", content_type="text/plain"), version=v1, is_test_run=True
        )
        self.assertFalse(bad_case.input_usable)
        self.assertEqual(bad_case.recommendation, CaseRun.REC_NEEDS_REVIEW)
        self.assertEqual(bad_case.review_status, CaseRun.REVIEW_PENDING)
        self.assertTrue(bad_case.reviews.filter(action=CaseReview.QUEUED).exists())

        # Timeout test (C04)
        pending_case, _ = combined_service.submit_case_run(
            wf, self.approver, _png_file("slow.png"), version=v1, is_test_run=True, run_sync=False
        )
        CaseRun.objects.filter(pk=pending_case.pk).update(created_at=timezone.now() - timedelta(hours=2))
        expired = combined_service.expire_timed_out_cases(timeout_seconds=60)
        self.assertEqual(expired, 1)
        pending_case.refresh_from_db()
        self.assertEqual(pending_case.recommendation, CaseRun.REC_NEEDS_REVIEW)
        self.assertEqual(pending_case.review_status, CaseRun.REVIEW_PENDING)
