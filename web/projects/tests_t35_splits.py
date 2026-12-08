"""T35: recording/session-aware dataset splits and post-split train-only augmentation."""

from __future__ import annotations

import hashlib

from .models import OperationEvent, OperationExecution, OperationLearningExample, OperationSourceRecording
from .operations import examples as learning_examples
from .operations import splits as learning_splits
from .tests_t19_durable import DurableExecutionBase


def _recording(source, user, tag: str) -> OperationSourceRecording:
    raw = f"t35-recording-{tag}".encode("utf-8")
    return OperationSourceRecording.objects.create(
        source=source,
        created_by=user,
        storage_key=f"operation-source-recordings/{source.id}/{tag}.mp4",
        filename=f"{tag}.mp4",
        sha256=hashlib.sha256(raw).hexdigest(),
        size_bytes=len(raw),
        width=64,
        height=48,
        duration_seconds=30.0,
    )


def _event(*, execution: OperationExecution, recording: OperationSourceRecording, session: int, ts_us: int) -> OperationEvent:
    identity = hashlib.sha256(f"{recording.sha256}:{session}:{ts_us}".encode("utf-8")).hexdigest()
    return OperationEvent.objects.create(
        execution=execution,
        identity_sha256=identity,
        kind=OperationEvent.KIND_DETECTOR,
        source=f"recording:{recording.id}",
        session=session,
        timestamp=f"{ts_us:016d}",
        payload={"time": ts_us / 1_000_000.0},
        payload_sha256=identity,
        bundle_sha256=execution.bundle_sha256,
        recording_sha256=recording.sha256,
    )


class RecordingSessionSplitsTests(DurableExecutionBase):
    def _verified(self, *, recording=None, event=None, time_pts: float, polarity: str = "positive", kind: str = "miss"):
        row, _ = learning_examples.add_example(
            operation=self.operation,
            recording=recording or self.recording,
            event=event,
            user=self.user,
            time_pts=time_pts,
            polarity=polarity,
            selection_kind=kind,
        )
        return learning_examples.set_example_status(
            example=row, user=self.user, status=OperationLearningExample.STATUS_VERIFIED
        )

    def test_by_recording_keeps_same_recording_frames_together_and_excludes_unverified(self):
        recordings = [self.recording] + [_recording(self.source, self.user, f"r{i}") for i in range(4)]
        for rec in recordings:
            for idx in range(3):
                self._verified(recording=rec, time_pts=float(idx + 1), polarity="positive" if idx < 2 else "negative", kind="miss" if idx < 2 else "verified_negative")

        # Unverified candidate and rejected items must not enter splits.
        learning_examples.add_example(
            operation=self.operation, recording=recordings[0], user=self.user, time_pts=9.0, polarity="positive", selection_kind="miss"
        )
        rej, _ = learning_examples.add_example(
            operation=self.operation, recording=recordings[1], user=self.user, time_pts=9.5, polarity="negative", selection_kind="extra"
        )
        learning_examples.set_example_status(example=rej, user=self.user, status=OperationLearningExample.STATUS_REJECTED)

        manifest = learning_splits.build_split_manifest(
            operation=self.operation,
            grouping=learning_splits.GROUPING_RECORDING,
        )
        self.assertEqual(manifest["schema"], "t35.learning_splits.v1")
        self.assertEqual(manifest["verified_total"], 15)
        self.assertEqual(manifest["excluded_counts"], {"candidate": 1, "rejected": 1})
        self.assertEqual(manifest["unique_groups"], 5)
        self.assertTrue(manifest["leakage_check"]["disjoint_source_groups"])
        self.assertEqual(manifest["leakage_check"]["shared_groups_across_splits"], 0)
        self.assertEqual(manifest["augmentation_policy"]["mode"], "post_split_train_only")

        train_shas = {item["recording_sha256"] for item in manifest["splits"]["train"]["items"]}
        val_shas = {item["recording_sha256"] for item in manifest["splits"]["val"]["items"]}
        test_shas = {item["recording_sha256"] for item in manifest["splits"]["test"]["items"]}
        self.assertTrue(train_shas and val_shas and test_shas)
        self.assertFalse(train_shas & val_shas)
        self.assertFalse(train_shas & test_shas)
        self.assertFalse(val_shas & test_shas)
        self.assertEqual(
            manifest["splits"]["train"]["count"] + manifest["splits"]["val"]["count"] + manifest["splits"]["test"]["count"],
            15,
        )

    def test_by_recording_session_groups_sessions_without_cross_split_leakage(self):
        rec_a = self.recording
        rec_b = _recording(self.source, self.user, "session-b")
        exec_a = OperationExecution.objects.create(
            bundle=self.bundle,
            recording=rec_a,
            created_by=self.user,
            bundle_sha256=self.bundle.snapshot_sha256,
            recording_sha256=rec_a.sha256,
            pins={},
            status=OperationExecution.SUCCEEDED,
        )
        exec_b = OperationExecution.objects.create(
            bundle=self.bundle,
            recording=rec_b,
            created_by=self.user,
            bundle_sha256=self.bundle.snapshot_sha256,
            recording_sha256=rec_b.sha256,
            pins={},
            status=OperationExecution.SUCCEEDED,
        )
        sessions = [
            (exec_a, rec_a, 1, 100_000),
            (exec_a, rec_a, 1, 200_000),  # same (rec_a, session 1)
            (exec_a, rec_a, 2, 300_000),
            (exec_b, rec_b, 1, 400_000),
            (exec_b, rec_b, 2, 500_000),
        ]
        created = []
        for ex_obj, rec, sess, ts_us in sessions:
            ev = _event(execution=ex_obj, recording=rec, session=sess, ts_us=ts_us)
            created.append(self._verified(recording=rec, event=ev, time_pts=ts_us / 1_000_000.0, kind="miss"))

        manifest = learning_splits.build_split_manifest(
            operation=self.operation,
            grouping=learning_splits.GROUPING_RECORDING_SESSION,
        )
        self.assertEqual(manifest["unique_groups"], 4)
        self.assertEqual(manifest["leakage_check"]["shared_groups_across_splits"], 0)

        group_to_split = {}
        item_to_split = {}
        for split_name in ("train", "val", "test"):
            for item in manifest["splits"][split_name]["items"]:
                item_to_split[item["id"]] = split_name
                if item["source_group_key"] in group_to_split:
                    self.assertEqual(group_to_split[item["source_group_key"]], split_name)
                group_to_split[item["source_group_key"]] = split_name

        # Both rows in (rec_a, session 1) share one split.
        self.assertEqual(item_to_split[str(created[0].id)], item_to_split[str(created[1].id)])

    def test_post_split_train_only_augmentation_never_touches_val_or_test(self):
        recordings = [self.recording] + [_recording(self.source, self.user, f"aug-{i}") for i in range(3)]
        for rec in recordings:
            self._verified(recording=rec, time_pts=1.0, kind="miss")

        manifest = learning_splits.build_split_manifest(operation=self.operation)
        seen_by_augmenter = []

        def fake_augmenter(item):
            seen_by_augmenter.append((item["id"], item["split"]))
            return [{"id": f"{item['id']}#flip", "content_sha256": item["content_sha256"], "time_pts": item["time_pts"]}]

        partition = learning_splits.build_training_partition(manifest, augmenter=fake_augmenter)
        self.assertTrue(seen_by_augmenter)
        self.assertTrue(all(split == "train" for _, split in seen_by_augmenter))

        self.assertEqual(len(partition["train"]), manifest["splits"]["train"]["count"] * 2)
        self.assertEqual(sum(1 for row in partition["train"] if row["is_augmented"]), manifest["splits"]["train"]["count"])
        self.assertTrue(all(not row["is_augmented"] for row in partition["val"]))
        self.assertTrue(all(not row["is_augmented"] for row in partition["test"]))

        # Guard rejects unsafe manifest policies.
        unsafe = {**manifest, "augmentation_policy": {"mode": "pre_split"}}
        with self.assertRaises(learning_splits.SplitError):
            learning_splits.build_training_partition(unsafe, augmenter=fake_augmenter)

    def test_manifest_determinism_and_splits_api_endpoint(self):
        self._verified(recording=self.recording, time_pts=1.0, kind="miss")
        m1 = learning_splits.build_split_manifest(operation=self.operation)

        # Adding unverified candidate does not alter verified assignments or manifest hash.
        learning_examples.add_example(
            operation=self.operation,
            recording=self.recording,
            user=self.user,
            time_pts=5.0,
            polarity="positive",
            selection_kind="miss",
        )
        m2 = learning_splits.build_split_manifest(operation=self.operation)
        self.assertEqual(m1["manifest_sha256"], m2["manifest_sha256"])

        resp = self.client.get(f"/api/operations/{self.operation.id}/learning-splits?grouping=by_recording&seed=7")
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertEqual(body["schema"], "t35.learning_splits.v1")
        self.assertEqual(body["split_config"]["seed"], 7)
        self.assertTrue(body["notes"])  # shortfall note because 1 group < 3 splits

        bad = self.client.get(f"/api/operations/{self.operation.id}/learning-splits?grouping=random")
        self.assertEqual(bad.status_code, 400)
