"""T36: guided teaching integration with operation drafts, compatible models, and lineage."""

from __future__ import annotations

import hashlib
from pathlib import Path

from django.contrib.auth import get_user_model

from .models import (
    DatasetVersion,
    ModelVersion,
    OperationDraft,
    OperationLearningExample,
    OperationModelBinding,
    OperationReleaseBundle,
    OperationSourceRecording,
    OperationTrainingJob,
    Project,
    TrainingRun,
)
from .operations import examples as learning_examples
from .operations import teaching as learning_teaching
from .tests import grant
from .tests_t19_durable import DurableExecutionBase


def _recording(source, user, tag: str) -> OperationSourceRecording:
    payload = f"t36-rec-{tag}".encode("utf-8")
    return OperationSourceRecording.objects.create(
        source=source,
        created_by=user,
        storage_key=f"operation-source-recordings/{source.id}/{tag}.mp4",
        filename=f"{tag}.mp4",
        sha256=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
        width=64,
        height=48,
        duration_seconds=20.0,
    )


def _trained_model(*, owner, name: str, version: int, stage: str, modality: str = "image", recipe: str | None = None) -> ModelVersion:
    project = Project.objects.create(name=name, modality=modality, recipe=recipe, task="Detect", labels=["person"])
    dv = DatasetVersion.objects.create(
        project=project, version=1, manifest={}, manifest_sha256=hashlib.sha256(f"{name}-dv".encode()).hexdigest(), created_by=owner
    )
    run = TrainingRun.objects.create(
        project=project,
        dataset_version=dv,
        backend="torchvision-frcnn",
        config={"epochs": 3},
        config_sha256=hashlib.sha256(f"{name}-cfg".encode()).hexdigest(),
        dataset_manifest_sha256=dv.manifest_sha256,
        status=TrainingRun.SUCCEEDED,
        created_by=owner,
    )
    return ModelVersion.objects.create(
        project=project,
        training_run=run,
        backend="torchvision-frcnn",
        task=recipe or "vision-detection",
        version=version,
        artifact_path=f"models/{name}-v{version}.pt",
        artifact_sha256=hashlib.sha256(f"{name}-v{version}".encode()).hexdigest(),
        artifact_size_bytes=1024,
        label_names=["person"],
        stage=stage,
    )


class GuidedTeachingTests(DurableExecutionBase):
    def setUp(self):
        super().setUp()
        self.compat_model = _trained_model(
            owner=self.user, name="People detector", version=2, stage=ModelVersion.APPROVED
        )
        self.candidate_model = _trained_model(
            owner=self.user, name="Unapproved detector", version=1, stage=ModelVersion.CANDIDATE
        )
        self.ocr_model = _trained_model(
            owner=self.user, name="OCR reader", version=1, stage=ModelVersion.APPROVED, recipe="handwriting-ocr"
        )
        foreign_user = get_user_model().objects.create_user("t36-foreign")
        self.foreign_model = _trained_model(
            owner=foreign_user, name="Foreign detector", version=1, stage=ModelVersion.APPROVED
        )

    def _add_verified_examples(self, count_recordings: int = 3):
        recordings = [self.recording] + [_recording(self.source, self.user, f"t36-{i}") for i in range(count_recordings - 1)]
        for idx, rec in enumerate(recordings):
            row, _ = learning_examples.add_example(
                operation=self.operation,
                recording=rec,
                user=self.user,
                time_pts=float(idx + 1),
                polarity="positive",
                selection_kind="miss",
            )
            learning_examples.set_example_status(
                example=row, user=self.user, status=OperationLearningExample.STATUS_VERIFIED
            )

    def test_compatible_starting_models_and_binding_priority(self):
        OperationModelBinding.objects.create(
            operation=self.operation,
            version=1,
            created_by=self.user,
            model_version=self.compat_model,
            compatibility={"compatible": True, "model_version_id": str(self.compat_model.id)},
            compatibility_sha256=hashlib.sha256(b"compat").hexdigest(),
        )
        resp = self.client.get(f"/api/operations/{self.operation.id}/teaching")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertEqual(data["schema"], "t36.teaching_overview.v1")

        compat = data["starting_models"]["compatible"]
        incompat = data["starting_models"]["incompatible"]
        compat_ids = [m["model_version_id"] for m in compat]
        self.assertEqual(compat_ids[0], str(self.compat_model.id))
        self.assertTrue(compat[0]["already_bound_to_operation"])
        self.assertGreaterEqual(len(compat_ids), 1)

        incompat_ids = {m["model_version_id"]: m["reason"] for m in incompat}
        self.assertIn(str(self.candidate_model.id), incompat_ids)
        self.assertIn(str(self.ocr_model.id), incompat_ids)
        self.assertNotIn(str(self.foreign_model.id), incompat_ids)

    def test_start_requires_verified_splits_stores_exact_lineage_and_keeps_bundles_untouched(self):
        # Pending candidate alone cannot start guided training.
        learning_examples.add_example(
            operation=self.operation, recording=self.recording, user=self.user, time_pts=1.0, polarity="positive", selection_kind="miss"
        )
        draft = OperationDraft.objects.filter(operation=self.operation).first()
        r_empty = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id), "draft_id": str(draft.id)},
            content_type="application/json",
        )
        self.assertEqual(r_empty.status_code, 400)

        # Incompatible candidate model is rejected (409).
        self._add_verified_examples(3)
        r_bad_model = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.candidate_model.id)},
            content_type="application/json",
        )
        self.assertEqual(r_bad_model.status_code, 409)

        # Valid start freezes split manifest digest, model digest, and config digest.
        bundle_before = self.bundle.snapshot_sha256
        r_ok = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={
                "base_model_version_id": str(self.compat_model.id),
                "draft_id": str(draft.id),
                "grouping": "by_recording_session",
                "preset": "balanced",
                "epochs": 6,
                "learning_rate": 0.0002,
            },
            content_type="application/json",
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.content)
        job = r_ok.json()["job"]
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["base_model"]["artifact_sha256"], self.compat_model.artifact_sha256)
        self.assertEqual(job["data_version"]["grouping"], "by_recording_session")
        self.assertEqual(job["data_version"]["augmentation_policy"], "post_split_train_only")
        self.assertTrue(job["data_version"]["leakage_free"])
        self.assertEqual(job["data_version"]["verified_example_count"], 3)
        self.assertEqual(job["config_version"]["config"]["epochs"], 6)
        self.assertEqual(len(job["config_version"]["config_sha256"]), 64)
        self.assertEqual(len(job["data_version"]["split_manifest_sha256"]), 64)

        # Second active job on the same operation returns 409.
        r_dup = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id)},
            content_type="application/json",
        )
        self.assertEqual(r_dup.status_code, 409)

        # Frozen lineage fields refuse mutation.
        row = OperationTrainingJob.objects.get(id=job["id"])
        row.config_sha256 = "f" * 64
        with self.assertRaises(ValueError):
            row.save()

        # Release bundle stays completely unchanged.
        self.assertEqual(OperationReleaseBundle.objects.get(id=self.bundle.id).snapshot_sha256, bundle_before)

    def test_progress_cancel_retry_and_role_guards(self):
        self._add_verified_examples(3)
        start = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id)},
            content_type="application/json",
        )
        self.assertEqual(start.status_code, 201)
        job_id = start.json()["job"]["id"]

        # Labeler cannot cancel/retry/start (requires train).
        self.user.is_superuser = False
        self.user.save(update_fields=["is_superuser"])
        grant(self.user, "labeler")
        r_403 = self.client.post(f"/api/operation-teaching-jobs/{job_id}/cancel")
        self.assertEqual(r_403.status_code, 403)

        grant(self.user, "trainer")
        cancelled = self.client.post(f"/api/operation-teaching-jobs/{job_id}/cancel")
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        self.assertEqual(cancelled.json()["job"]["status"], "cancelled")
        self.assertFalse(cancelled.json()["job"]["can_cancel"])
        self.assertTrue(cancelled.json()["job"]["can_retry"])

        # Cancelling again returns 409.
        self.assertEqual(self.client.post(f"/api/operation-teaching-jobs/{job_id}/cancel").status_code, 409)

        # Retry spawns a fresh queued job linked via retried_from_id, then runs to completion.
        retried = self.client.post(f"/api/operation-teaching-jobs/{job_id}/retry")
        self.assertEqual(retried.status_code, 201, retried.content)
        retried_job = retried.json()["job"]
        self.assertEqual(retried_job["status"], "queued")
        self.assertEqual(retried_job["retried_from_id"], job_id)

        finished = learning_teaching.run_teaching_job(OperationTrainingJob.objects.get(id=retried_job["id"]))
        self.assertEqual(finished.status, OperationTrainingJob.SUCCEEDED)
        self.assertEqual(finished.progress, 1.0)
        self.assertEqual(finished.metrics["split_manifest_sha256"], retried_job["data_version"]["split_manifest_sha256"])

        detail = self.client.get(f"/api/operation-teaching-jobs/{retried_job['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["job"]["status"], "succeeded")

        # Retrying a succeeded job is refused cleanly (409).
        self.assertEqual(self.client.post(f"/api/operation-teaching-jobs/{retried_job['id']}/retry").status_code, 409)

        # Cross-owner access is 404.
        other = get_user_model().objects.create_user("t36-stranger")
        grant(other, "approver")
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/api/operations/{self.operation.id}/teaching").status_code, 404)
        self.assertEqual(self.client.post(f"/api/operation-teaching-jobs/{retried_job['id']}/cancel").status_code, 404)

    def test_operations_console_exposes_teaching_ui_and_resume_hook(self):
        response = self.client.get("/operations")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="teaching-section"')
        self.assertContains(response, 'id="teaching-jobs-list"')
        self.assertContains(response, "operation-teaching.js")
        guide_js = (Path(__file__).resolve().parent / "static" / "projects" / "operation-setup-guide.js").read_text(encoding="utf-8")
        self.assertIn("athena:guide-section-focus", guide_js)
