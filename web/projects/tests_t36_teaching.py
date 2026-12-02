"""T36: guided teaching integration with operation drafts, compatible models, and lineage."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone
from PIL import Image

from .models import (
    DatasetVersion,
    ModelVersion,
    OperationDraft,
    OperationLearningExample,
    OperationModelBinding,
    OperationReleaseBundle,
    OperationSourceRecording,
    OperationTrainingBox,
    OperationTrainingFrame,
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
        backend="torchvision-fasterrcnn",
        config={"epochs": 3},
        config_sha256=hashlib.sha256(f"{name}-cfg".encode()).hexdigest(),
        dataset_manifest_sha256=dv.manifest_sha256,
        status=TrainingRun.SUCCEEDED,
        created_by=owner,
    )
    artifact_path = f"models/{name}-v{version}.pt"
    artifact_bytes = f"{name}-v{version}".encode()
    absolute_artifact = Path(settings.DATA_HOME) / artifact_path
    absolute_artifact.parent.mkdir(parents=True, exist_ok=True)
    absolute_artifact.write_bytes(artifact_bytes)
    return ModelVersion.objects.create(
        project=project,
        training_run=run,
        backend="torchvision-fasterrcnn",
        task=recipe or "vision-detection",
        version=version,
        artifact_path=artifact_path,
        artifact_sha256=hashlib.sha256(artifact_bytes).hexdigest(),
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
            row.session = 1
            row.save(update_fields=["session"])
            image = Image.new("RGB", (64, 48), color=(32, 80, 128))
            stream = io.BytesIO()
            image.save(stream, format="PNG")
            frame_bytes = stream.getvalue()
            frame_sha = hashlib.sha256(frame_bytes).hexdigest()
            storage_key = default_storage.save(
                f"operation-training-frames/test/{row.id}-{frame_sha}.png", ContentFile(frame_bytes)
            )
            frame = OperationTrainingFrame.objects.create(
                operation=self.operation,
                example=row,
                recording=rec,
                recording_sha256=rec.sha256,
                time_pts=row.time_pts,
                session=1,
                storage_key=storage_key,
                frame_sha256=frame_sha,
                width=64,
                height=48,
                status=OperationTrainingFrame.STATUS_VERIFIED,
                created_by=self.user,
                verified_by=self.user,
                verified_at=timezone.now(),
            )
            OperationTrainingBox.objects.create(
                frame=frame,
                label="person",
                x=0.1,
                y=0.1,
                width=0.4,
                height=0.6,
                created_by=self.user,
            )

    def _install_real_torchvision_checkpoint(self):
        import torch

        from projects.training.torchvision_frcnn import ARTIFACT_FORMAT, TorchvisionFasterRCNN

        torch.set_num_threads(2)
        backend = TorchvisionFasterRCNN()
        model = backend.build_model(2)
        artifact = Path(settings.DATA_HOME) / self.compat_model.artifact_path
        torch.save(
            {
                "format": ARTIFACT_FORMAT,
                "labels": ["person"],
                "pretrained": "none",
                "frozen_bn": False,
                "initial_model_sha256": None,
                "state_dict": model.state_dict(),
            },
            artifact,
        )
        body = artifact.read_bytes()
        self.compat_model.artifact_sha256 = hashlib.sha256(body).hexdigest()
        self.compat_model.artifact_size_bytes = len(body)
        from django.db.models import Model

        Model.save(
            self.compat_model,
            update_fields=["artifact_sha256", "artifact_size_bytes"],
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

    def test_start_refuses_timestamp_only_examples_without_verified_frames(self):
        example, _ = learning_examples.add_example(
            operation=self.operation,
            recording=self.recording,
            user=self.user,
            time_pts=1.0,
            polarity="positive",
            selection_kind="miss",
        )
        learning_examples.set_example_status(
            example=example, user=self.user, status=OperationLearningExample.STATUS_VERIFIED
        )
        response = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id)},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("verified extracted frame", response.json()["error"].lower())

    def test_starting_model_must_have_a_present_unmodified_artifact(self):
        artifact = Path(settings.DATA_HOME) / self.compat_model.artifact_path
        artifact.unlink()
        missing = learning_teaching.check_starting_model_compatibility(self.operation, self.compat_model)
        self.assertFalse(missing["compatible"])
        self.assertIn("artifact", missing["reason"].lower())
        overview = self.client.get(f"/api/operations/{self.operation.id}/teaching")
        self.assertEqual(overview.status_code, 200)
        incompatible = overview.json()["starting_models"]["incompatible"]
        entry = next(item for item in incompatible if item["model_version_id"] == str(self.compat_model.id))
        self.assertIn("artifact", entry["reason"].lower())

        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"tampered weights")
        changed = learning_teaching.check_starting_model_compatibility(self.operation, self.compat_model)
        self.assertFalse(changed["compatible"])
        self.assertIn("checksum", changed["reason"].lower())

        self._add_verified_examples(3)
        refused = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id)},
            content_type="application/json",
        )
        self.assertEqual(refused.status_code, 409)
        self.assertIn("checksum", refused.json()["error"].lower())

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

    def test_teaching_registers_backend_result_and_held_out_evaluation(self):
        self._add_verified_examples(3)
        self._install_real_torchvision_checkpoint()
        start = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id), "epochs": 1},
            content_type="application/json",
        )
        self.assertEqual(start.status_code, 201, start.content)
        job = OperationTrainingJob.objects.get(id=start.json()["job"]["id"])
        finished = learning_teaching.run_teaching_job(job)

        self.assertEqual(finished.status, OperationTrainingJob.SUCCEEDED, finished.error)
        self.assertIsNotNone(finished.result_model_version_id)
        self.assertTrue(finished.metrics["held_out"]["available"])
        self.assertGreater(finished.metrics["held_out"]["data"]["images"], 0)
        registered = finished.result_model_version
        artifact = Path(settings.DATA_HOME) / registered.artifact_path
        self.assertTrue(artifact.is_file())
        self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(), registered.artifact_sha256)
        self.assertEqual(registered.stage, ModelVersion.CANDIDATE)
        self.assertEqual(registered.training_run.status, TrainingRun.SUCCEEDED)

    def test_real_backend_failure_does_not_register_candidate_artifact(self):
        self._add_verified_examples(3)
        self._install_real_torchvision_checkpoint()
        start = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id), "epochs": 1},
            content_type="application/json",
        )
        self.assertEqual(start.status_code, 201, start.content)
        job = OperationTrainingJob.objects.get(id=start.json()["job"]["id"])

        from projects.training.torchvision_frcnn import TorchvisionFasterRCNN

        real_train = TorchvisionFasterRCNN.train

        def train_then_fail(backend, dataset_dir, config, progress_cb, cancel_cb, *, initial_checkpoint=None):
            real_train(
                backend,
                dataset_dir,
                config,
                progress_cb,
                cancel_cb,
                initial_checkpoint=initial_checkpoint,
            )
            raise RuntimeError("test failure after real detector training")

        with mock.patch.object(TorchvisionFasterRCNN, "train", train_then_fail):
            finished = learning_teaching.run_teaching_job(job)

        self.assertEqual(finished.status, OperationTrainingJob.FAILED)
        self.assertIn("test failure after real detector training", finished.error)
        self.assertIsNone(finished.result_model_version_id)
        self.assertFalse(TrainingRun.objects.filter(config__operation_training_job_id=str(job.id)).exists())
        self.assertFalse(ModelVersion.objects.filter(artifact_path__contains=str(job.id)).exists())

    def test_running_cancellation_stops_real_backend_before_artifact_registration(self):
        self._add_verified_examples(3)
        self._install_real_torchvision_checkpoint()
        start = self.client.post(
            f"/api/operations/{self.operation.id}/teaching-jobs",
            data={"base_model_version_id": str(self.compat_model.id), "epochs": 1},
            content_type="application/json",
        )
        self.assertEqual(start.status_code, 201, start.content)
        job = OperationTrainingJob.objects.get(id=start.json()["job"]["id"])
        from projects.training.torchvision_frcnn import TorchvisionFasterRCNN

        real_train = TorchvisionFasterRCNN.train

        def cancel_then_train(backend, dataset_dir, config, progress_cb, cancel_cb, *, initial_checkpoint=None):
            current = OperationTrainingJob.objects.get(pk=job.pk)
            learning_teaching.cancel_teaching_job(job=current, user=self.user)
            return real_train(
                backend,
                dataset_dir,
                config,
                progress_cb,
                cancel_cb,
                initial_checkpoint=initial_checkpoint,
            )

        with mock.patch.object(TorchvisionFasterRCNN, "train", cancel_then_train):
            finished = learning_teaching.run_teaching_job(job)

        self.assertEqual(finished.status, OperationTrainingJob.CANCELLED, finished.error)
        self.assertIsNone(finished.result_model_version_id)
        self.assertFalse(ModelVersion.objects.filter(artifact_path__contains=str(job.id)).exists())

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

        # Retry creates a fresh job with the same frozen lineage.
        retried = self.client.post(f"/api/operation-teaching-jobs/{job_id}/retry")
        self.assertEqual(retried.status_code, 201, retried.content)
        retried_job = retried.json()["job"]
        self.assertEqual(retried_job["status"], "queued")
        self.assertEqual(retried_job["retried_from_id"], job_id)

        finished = learning_teaching.run_teaching_job(OperationTrainingJob.objects.get(id=retried_job["id"]))
        self.assertEqual(finished.status, OperationTrainingJob.FAILED)
        self.assertIn("torch", finished.error.lower())
        self.assertIsNone(finished.result_model_version_id)
        self.assertLess(finished.progress, 1.0)

        detail = self.client.get(f"/api/operation-teaching-jobs/{retried_job['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["job"]["status"], "failed")

        # A failed job remains retryable without mutating its frozen inputs.
        retry_again = self.client.post(f"/api/operation-teaching-jobs/{retried_job['id']}/retry")
        self.assertEqual(retry_again.status_code, 201, retry_again.content)
        self.assertEqual(retry_again.json()["job"]["status"], "queued")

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
