"""T37: source-bound stills, verified detector boxes, and explicit empty frames."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .models import OperationLearningExample
from .operations import detection_dataset
from .operations import examples as learning_examples
from .tests_t19_durable import DurableExecutionBase


class TrainingFrameReviewApiTests(DurableExecutionBase):
    def _example(self, *, pts=0.4, polarity="positive", kind="miss"):
        row, _ = learning_examples.add_example(
            operation=self.operation,
            user=self.user,
            time_pts=pts,
            polarity=polarity,
            selection_kind=kind,
            recording=self.recording,
        )
        return row

    def _extract(self, example):
        return self.client.post(
            f"/api/operations/{self.operation.id}/training-frames",
            data={"example_id": str(example.id)},
            content_type="application/json",
        )

    def test_extracted_frame_accepts_normalized_box_and_is_reviewer_verified(self):
        example = self._example()
        extracted = self._extract(example)
        self.assertEqual(extracted.status_code, 201, extracted.content)
        frame = extracted.json()["frame"]
        self.assertEqual(frame["recording_sha256"], self.recording.sha256)
        self.assertEqual(frame["time_pts"], example.time_pts)
        self.assertEqual(frame["session"], 1)
        self.assertEqual((frame["width"], frame["height"]), (64, 48))
        self.assertEqual(len(frame["frame_sha256"]), 64)
        self.assertTrue(frame["image_url"].startswith("/api/operation-training-frames/"))

        edited = self.client.post(
            f"/api/operation-training-frames/{frame['id']}/annotations",
            data={"boxes": [{"label": "person", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}]},
            content_type="application/json",
        )
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(edited.json()["frame"]["boxes"], [
            {"label": "person", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
        ])

        reviewed = self.client.post(
            f"/api/operation-training-frames/{frame['id']}/review",
            data={"status": "verified"},
            content_type="application/json",
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.content)
        self.assertEqual(reviewed.json()["frame"]["status"], "verified")
        self.assertFalse(reviewed.json()["frame"]["verified_empty"])
        self.assertTrue(reviewed.json()["frame"]["verified_by"])

    def test_negative_example_requires_explicit_reviewed_empty_frame(self):
        example = self._example(pts=0.6, polarity=OperationLearningExample.POLARITY_NEGATIVE,
                                kind=OperationLearningExample.KIND_VERIFIED_NEGATIVE)
        frame = self._extract(example)
        self.assertEqual(frame.status_code, 201, frame.content)
        frame_id = frame.json()["frame"]["id"]

        implicit = self.client.post(
            f"/api/operation-training-frames/{frame_id}/review",
            data={"status": "verified"},
            content_type="application/json",
        )
        self.assertEqual(implicit.status_code, 400, implicit.content)

        explicit = self.client.post(
            f"/api/operation-training-frames/{frame_id}/review",
            data={"status": "verified", "verified_empty": True},
            content_type="application/json",
        )
        self.assertEqual(explicit.status_code, 200, explicit.content)
        self.assertTrue(explicit.json()["frame"]["verified_empty"])

    def test_box_validation_refuses_out_of_frame_and_zero_area_geometry(self):
        example = self._example()
        extracted = self._extract(example)
        self.assertEqual(extracted.status_code, 201, extracted.content)
        frame_id = extracted.json()["frame"]["id"]
        for box in (
            {"label": "person", "x": 0.8, "y": 0.2, "width": 0.3, "height": 0.4},
            {"label": "person", "x": 0.1, "y": 0.2, "width": 0.0, "height": 0.4},
        ):
            response = self.client.post(
                f"/api/operation-training-frames/{frame_id}/annotations",
                data={"boxes": [box]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 400, response.content)

    def test_extraction_refuses_changed_recording_without_creating_frame(self):
        example = self._example()
        from django.core.files.storage import default_storage

        with default_storage.open(self.recording.storage_key, "wb") as stored:
            stored.write(b"tampered recording")
        response = self._extract(example)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("changed", response.json()["error"].lower())

    def test_materialized_training_archive_binds_verified_frame_and_box_checksums(self):
        example = self._example()
        extracted = self._extract(example)
        self.assertEqual(extracted.status_code, 201, extracted.content)
        frame = extracted.json()["frame"]
        edited = self.client.post(
            f"/api/operation-training-frames/{frame['id']}/annotations",
            data={"boxes": [{"label": "person", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}]},
            content_type="application/json",
        )
        self.assertEqual(edited.status_code, 200, edited.content)
        reviewed = self.client.post(
            f"/api/operation-training-frames/{frame['id']}/review",
            data={"status": "verified"},
            content_type="application/json",
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.content)

        artifact = detection_dataset.materialize_training_dataset(
            operation=self.operation,
            split_manifest={
                "grouping": "by_recording_session",
                "splits": {
                    "train": {"items": [{"id": str(example.id), "split": "train"}]},
                    "val": {"items": []},
                    "test": {"items": []},
                },
            },
        )
        self.assertEqual(len(artifact.sha256), 64)
        self.assertEqual(len(artifact.manifest_sha256), 64)
        verified = detection_dataset.verify_materialized_dataset(artifact.storage_key, artifact.sha256)
        self.assertEqual(verified["samples"][0]["frame_sha256"], frame["frame_sha256"])
        self.assertEqual(verified["samples"][0]["session"], 1)
        self.assertEqual(verified["samples"][0]["boxes"], [
            {"label": "person", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
        ])
        with tempfile.TemporaryDirectory() as destination:
            backend_manifest, labels = detection_dataset.export_backend_dataset(
                storage_key=artifact.storage_key,
                expected_sha256=artifact.sha256,
                destination=destination,
            )
            self.assertEqual(labels, ["person"])
            self.assertTrue((Path(destination) / "images/train" / f"{example.id}.png").is_file())
            self.assertEqual(
                (Path(destination) / "labels/train" / f"{example.id}.txt").read_text(encoding="ascii"),
                "0 0.250000000 0.400000000 0.300000000 0.400000000\n",
            )
            self.assertEqual(backend_manifest["manifest_sha256"], artifact.manifest_sha256)
