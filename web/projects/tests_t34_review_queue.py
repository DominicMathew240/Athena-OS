"""T34: review queue provenance, candidate/truth separation, sampling, and bulk review."""

from __future__ import annotations

import hashlib

from django.contrib.auth import get_user_model

from .models import OperationLearningExample, OperationSourceRecording
from .operations import examples as learning_examples
from .tests import grant
from .tests_t19_durable import DurableExecutionBase


def _make_recording(source, user, tag: str) -> OperationSourceRecording:
    payload = f"recording-{tag}".encode("utf-8")
    return OperationSourceRecording.objects.create(
        source=source,
        created_by=user,
        storage_key=f"operation-source-recordings/{source.id}/{tag}.mp4",
        filename=f"{tag}.mp4",
        sha256=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
        width=64,
        height=48,
        duration_seconds=30.0,
    )


class ReviewQueueApiTests(DurableExecutionBase):
    def _add(self, *, recording=None, time_pts: float, polarity: str = "positive", kind: str = "miss", note: str = ""):
        row, _ = learning_examples.add_example(
            operation=self.operation,
            recording=recording or self.recording,
            user=self.user,
            time_pts=time_pts,
            polarity=polarity,
            selection_kind=kind,
            note=note,
        )
        return row

    def test_provenance_and_truth_separation(self):
        pos = self._add(time_pts=1.0, polarity="positive", kind="miss", note="Missed person")
        neg = self._add(time_pts=2.5, polarity="negative", kind="extra", note="Candidate extra")
        rej = self._add(time_pts=4.0, polarity="negative", kind="extra", note="Shadow flicker")
        self._add(time_pts=5.0, polarity="negative", kind="verified_negative", note="Empty bay")

        r0 = self.client.get(f"/api/operations/{self.operation.id}/review-queue")
        self.assertEqual(r0.status_code, 200, r0.content)
        data0 = r0.json()
        self.assertEqual(data0["schema"], "t34.review_queue.v1")
        # Pending candidates stay strictly separated from already-verified truth.
        self.assertEqual(
            data0["counts"],
            {"candidate": 3, "verified": 1, "rejected": 0, "positive_verified": 0, "negative_verified": 1},
        )
        self.assertEqual(len(data0["items"]), 3)
        self.assertTrue(all(item["status"] == "candidate" for item in data0["items"]))
        first = data0["items"][0]
        self.assertEqual(first["author"], f"u{self.user.id}")
        self.assertEqual(first["site_name"], self.site.name)
        self.assertEqual(first["source_label"], self.recording.filename)
        self.assertTrue(first["created_at"])
        self.assertIsNone(first["verified_by"])

        learning_examples.set_example_status(example=pos, user=self.user, status=OperationLearningExample.STATUS_VERIFIED)
        learning_examples.set_example_status(example=neg, user=self.user, status=OperationLearningExample.STATUS_VERIFIED)
        learning_examples.set_example_status(example=rej, user=self.user, status=OperationLearningExample.STATUS_REJECTED)

        r1 = self.client.get(f"/api/operations/{self.operation.id}/review-queue")
        self.assertEqual(r1.status_code, 200)
        data1 = r1.json()
        self.assertEqual(
            data1["counts"],
            {"candidate": 0, "verified": 3, "rejected": 1, "positive_verified": 1, "negative_verified": 2},
        )
        self.assertEqual(data1["items"], [])

        r_truth = self.client.get(f"/api/operations/{self.operation.id}/learning-examples?status=verified")
        self.assertEqual(r_truth.status_code, 200)
        truth = r_truth.json()["examples"]
        self.assertEqual(len(truth), 3)
        self.assertEqual(truth[0]["verified_by"], f"u{self.user.id}")

    def test_round_robin_sampling_and_burst_suppression(self):
        rec_b = _make_recording(self.source, self.user, "cam-b")
        # Burst on primary recording within 1s (0.10, 0.25, 0.40 -> only 0.10 kept at 1s spacing), plus 2.50.
        self._add(recording=self.recording, time_pts=0.10, kind="miss")
        self._add(recording=self.recording, time_pts=0.25, kind="miss")
        self._add(recording=self.recording, time_pts=0.40, kind="miss")
        self._add(recording=self.recording, time_pts=2.50, kind="miss")
        # Second recording examples.
        b1 = self._add(recording=rec_b, time_pts=0.50, kind="miss")
        b2 = self._add(recording=rec_b, time_pts=2.00, kind="miss")

        resp = self.client.get(f"/api/operations/{self.operation.id}/review-queue?min_spacing_seconds=1.0")
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        policy = body["sampling_policy"]
        self.assertEqual(policy["total_pending"], 6)
        self.assertEqual(policy["suppressed_nearby"], 2)
        self.assertEqual(policy["shown"], 4)
        self.assertEqual(policy["strategy"], "round_robin_by_recording_and_kind")

        # Round-robin alternates across recordings so one bursty clip cannot monopolize the top slots.
        shas = [item["recording_sha256"] for item in body["items"]]
        self.assertEqual(len(set(shas[:2])), 2)
        self.assertIn(str(b1.id), {item["id"] for item in body["items"]})
        self.assertIn(str(b2.id), {item["id"] for item in body["items"]})

        dense = self.client.get(f"/api/operations/{self.operation.id}/review-queue?include_dense=1")
        self.assertEqual(dense.status_code, 200)
        self.assertEqual(dense.json()["sampling_policy"]["suppressed_nearby"], 0)
        self.assertEqual(dense.json()["sampling_policy"]["shown"], 6)

    def test_queue_bounds_and_validation(self):
        for idx in range(4):
            self._add(time_pts=float(idx * 2 + 1), kind="miss")

        r_lim = self.client.get(f"/api/operations/{self.operation.id}/review-queue?max_items=2")
        self.assertEqual(r_lim.status_code, 200)
        self.assertEqual(r_lim.json()["sampling_policy"]["shown"], 2)
        self.assertTrue(r_lim.json()["sampling_policy"]["truncated"])

        for bad in ("max_items=0", "max_items=99", "min_spacing_seconds=-1", "polarity=unknown"):
            r_bad = self.client.get(f"/api/operations/{self.operation.id}/review-queue?{bad}")
            self.assertEqual(r_bad.status_code, 400, bad)

    def test_bulk_verify_reject_and_role_permissions(self):
        ex1 = self._add(time_pts=1.0, kind="miss")
        ex2 = self._add(time_pts=3.0, kind="miss")

        # Non-superuser with only 'labeler' cannot bulk verify/reject (requires 'train').
        self.user.is_superuser = False
        self.user.save(update_fields=["is_superuser"])
        grant(self.user, "labeler")
        r_denied = self.client.post(
            f"/api/operations/{self.operation.id}/review-queue/bulk",
            data={"example_ids": [str(ex1.id), str(ex2.id)], "status": "verified"},
            content_type="application/json",
        )
        self.assertEqual(r_denied.status_code, 403)

        grant(self.user, "trainer")
        r_ok = self.client.post(
            f"/api/operations/{self.operation.id}/review-queue/bulk",
            data={"example_ids": [str(ex1.id), str(ex2.id)], "status": "verified", "note": "Checked batch"},
            content_type="application/json",
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.content)
        self.assertEqual(r_ok.json()["updated_count"], 2)
        self.assertEqual(r_ok.json()["counts"]["positive_verified"], 2)

        # Stranger gets 404 (owner isolation).
        stranger = get_user_model().objects.create_user("t34-stranger")
        grant(stranger, "approver")
        self.client.force_login(stranger)
        r_404 = self.client.post(
            f"/api/operations/{self.operation.id}/review-queue/bulk",
            data={"example_ids": [str(ex1.id)], "status": "rejected"},
            content_type="application/json",
        )
        self.assertEqual(r_404.status_code, 404)

    def test_operations_console_includes_review_queue_ui(self):
        response = self.client.get("/operations")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="review-queue-section"')
        self.assertContains(response, 'id="review-queue-list"')
        self.assertContains(response, 'id="review-splits-panel"')
        self.assertContains(response, "operation-review-queue.js")
