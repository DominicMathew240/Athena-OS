"""Comprehensive tests for B05, P1 (F01–F05), P2 (G01–G05), and Research (G06–G07)."""

from __future__ import annotations

import io
import json
import struct
import wave
from datetime import datetime, timedelta, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from . import (
    combined_service,
    mixed_and_import,
    multimodal_experiment,
    multimodal_runtime,
    permissions,
    platform_governance,
    sensors_and_signals,
)
from .models import Asset, BoxAnnotation, ModelVersion, Project, SensorFeed, SensorReading
from .training.lifecycle import LifecycleError

User = get_user_model()


def _make_user(username: str, role: str | None = None, *, superuser: bool = False):
    user = User.objects.create_user(username=username, password="pw", is_superuser=superuser)
    if role:
        group, _ = Group.objects.get_or_create(name=permissions.GROUP_NAMES[role])
        user.groups.add(group)
    return user


def _wav_bytes(duration_s: float = 0.1, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    n = int(duration_s * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{n}h", *([1000, -1000] * (n // 2))))
    return buf.getvalue()


class B05PlainResultsTests(TestCase):
    def setUp(self):
        self.approver = _make_user("b05_app", permissions.APPROVER)

    def test_workflow_results_surfaces_inadequate_evidence_and_approval_pending(self):
        p1 = Project.objects.create(name="P1", modality="image", recipe="vision-detection", labels=["dent"])
        p2 = Project.objects.create(name="P2", modality="image", recipe="vision-detection", labels=["label"])
        ModelVersion.objects.create(
            project=p1,
            version=1,
            backend="torchvision-fasterrcnn",
            task="vision-detection",
            label_names=["dent"],
            artifact_path="models/p1.bin",
            artifact_sha256="a" * 64,
            stage=ModelVersion.CANDIDATE,
            evaluation={"available": False},
        )
        wf = combined_service.create_workflow_draft(
            self.approver,
            slots=[
                {"slot_key": "damage", "title": "Find damage", "mode": "new", "project_id": str(p1.id)},
                {"slot_key": "label", "title": "Check label", "mode": "new", "project_id": str(p2.id)},
            ],
        )
        self.client.force_login(self.approver)
        res = self.client.get(f"/api/workflows/{wf.id}/results")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["all_approved"])
        s0 = body["slots"][0]
        self.assertTrue(s0["approval_pending"])
        self.assertTrue(s0["inadequate_evidence"])
        self.assertIn("Too few examples to tell", s0["headline"])
        self.assertIn("approval is still pending", s0["approval_notice"])


class P1MultimodalTests(TestCase):
    """Master Tasks F01–F05."""

    def setUp(self):
        self.trainer = _make_user("p1_trainer", permissions.TRAINER)

    def test_f01_audio_waveform_recording_splits_and_runtime(self):
        wav = _wav_bytes()
        wf = multimodal_runtime.audio_waveform_summary(wav)
        self.assertEqual(wf["sample_rate_hz"], 8000)
        self.assertGreater(len(wf["waveform_peaks"]), 0)

        proj = Project.objects.create(name="Motors", modality="audio", recipe="audio-classification", labels=["bearing_fault"])
        for i in range(4):
            Asset.objects.create(
                project=proj,
                filename=f"clip_{i}.wav",
                storage_key=f"audio/{proj.id}/{i}.wav",
                content_type="audio/wav",
                sha256=f"{i}" * 64,
                size_bytes=len(wav),
                width=0,
                height=0,
                metadata={"source_recording": f"rec-{i}"},
            )
        splits = multimodal_runtime.audio_recording_splits(proj, seed=7)
        self.assertEqual(splits["recording_count"], 4)
        # Warns when no ordinary background-noise class is present
        self.assertTrue(any("background-noise" in w for w in splits["warnings"]))

        model = ModelVersion.objects.create(
            project=proj,
            version=1,
            backend="audio-wav-cnn",
            task="audio-classification",
            label_names=["bearing_fault"],
            artifact_path="models/a.bin",
            artifact_sha256="b" * 64,
            stage=ModelVersion.APPROVED,
            evaluation={"confused_pairs": [["bearing_fault", "belt_slip"]]},
        )

        class _AudioBackend:
            def predict_clip(self, artifact, raw):
                return {"label": "bearing_fault", "confidence": 0.88}

        out = multimodal_runtime.predict_audio_clip(proj, self.trainer, wav, model=model, backend=_AudioBackend())
        self.assertEqual(out["prediction"]["label"], "bearing_fault")
        self.assertTrue(out["human_review_required"])

    def test_f02_text_mapping_bad_rows_and_single_message_runtime(self):
        csv_raw = b"message,category\nPackage arrived dented,damage\n,damage\nLabel missing on parcel,missing_label\n"
        prev = multimodal_runtime.preview_text_csv_mapping(csv_raw)
        self.assertEqual(prev["mapping"]["text_column"], "message")
        self.assertEqual(prev["mapping"]["label_column"], "category")
        self.assertEqual(prev["valid_count"], 2)
        self.assertEqual(prev["bad_count"], 1)

        proj = Project.objects.create(name="Tickets", modality="text", recipe="text-classification", labels=[])
        imp = multimodal_runtime.import_mapped_text_csv(proj, self.trainer, csv_raw)
        self.assertEqual(imp["preview"]["valid_count"], 2)
        proj.refresh_from_db()
        self.assertEqual(sorted(proj.labels), ["damage", "missing_label"])

        model = ModelVersion.objects.create(
            project=proj,
            version=1,
            backend="text-sklearn",
            task="text-classification",
            label_names=["damage", "missing_label"],
            artifact_path="models/t.bin",
            artifact_sha256="c" * 64,
            stage=ModelVersion.APPROVED,
        )

        class _TextBackend:
            def predict_text(self, artifact, text):
                return {"label": "damage", "confidence": 0.91}

        pred = multimodal_runtime.predict_text_message(proj, self.trainer, "Corner crushed", model=model, backend=_TextBackend())
        self.assertEqual(pred["prediction"]["label"], "damage")

    def test_f03_tabular_leakage_warnings_and_single_row_runtime(self):
        csv_raw = b"order_id,weight_kg,final_resolution,delayed\n1001,2.5,refunded,yes\n1002,1.1,none,no\n"
        prev = multimodal_runtime.preview_tabular_schema(csv_raw, target_column="delayed")
        self.assertEqual(prev["problem_type"], "classification")
        kinds = {w["column"]: w["kind"] for w in prev["warnings"]}
        self.assertEqual(kinds.get("order_id"), "identifier")
        self.assertEqual(kinds.get("final_resolution"), "post_outcome_leakage")

        proj = Project.objects.create(name="Delays", modality="table", recipe="tabular-prediction", labels=["yes", "no"])
        model = ModelVersion.objects.create(
            project=proj,
            version=1,
            backend="tabular-sklearn",
            task="tabular-prediction",
            label_names=["yes", "no"],
            artifact_path="models/tab.bin",
            artifact_sha256="d" * 64,
            stage=ModelVersion.APPROVED,
        )

        class _TabBackend:
            def predict_row(self, artifact, row):
                return {"prediction": "yes", "confidence": 0.77}

        res = multimodal_runtime.predict_tabular_row(proj, self.trainer, {"weight_kg": 9.4}, model=model, backend=_TabBackend())
        self.assertEqual(res["prediction"]["prediction"], "yes")

    def test_f04_mixed_input_pairing_rules(self):
        now = datetime(2026, 12, 15, 8, 0, tzinfo=dt_timezone.utc)
        photo = {"case_id": "PKG-100", "outcome": "clear", "reason_code": "no_damage", "reason_text": "No damage."}
        fresh_row = {"case_id": "PKG-100", "outcome": "clear", "reason_text": "Weight OK.", "updated_at": now.isoformat(), "source": "wms"}

        # Valid confirmed pair -> no_issue_flagged
        ok = mixed_and_import.evaluate_mixed_input_case(
            case_id="PKG-100", photo_step=photo, spreadsheet_rows=[fresh_row], pairing_confirmed=True, now=now
        )
        self.assertEqual(ok["recommendation"], "no_issue_flagged")
        self.assertEqual(ok["pairing_status"], "paired")

        # Duplicate rows for same case_id -> needs_review
        dup = mixed_and_import.evaluate_mixed_input_case(
            case_id="PKG-100", photo_step=photo, spreadsheet_rows=[fresh_row, fresh_row], pairing_confirmed=True, now=now
        )
        self.assertEqual(dup["recommendation"], "needs_review")
        self.assertEqual(dup["pairing_status"], "duplicate_case_id")

        # Stale row -> needs_review
        stale_row = {**fresh_row, "updated_at": (now - timedelta(hours=5)).isoformat()}
        stale = mixed_and_import.evaluate_mixed_input_case(
            case_id="PKG-100", photo_step=photo, spreadsheet_rows=[stale_row], pairing_confirmed=True, max_row_age_seconds=300, now=now
        )
        self.assertEqual(stale["recommendation"], "needs_review")
        self.assertEqual(stale["pairing_status"], "stale_spreadsheet_row")

        # Unconfirmed pairing -> needs_review
        unconf = mixed_and_import.evaluate_mixed_input_case(
            case_id="PKG-100", photo_step=photo, spreadsheet_rows=[fresh_row], pairing_confirmed=False, now=now
        )
        self.assertEqual(unconf["recommendation"], "needs_review")
        self.assertEqual(unconf["pairing_status"], "pairing_unconfirmed")

    def test_f05_coco_yolo_import_preview_commit_rollback_and_fixtures(self):
        proj = Project.objects.create(name="ImportProj", modality="image", recipe="vision-detection", labels=["dent"])
        Asset.objects.create(
            project=proj,
            filename="pkg_01.png",
            storage_key=f"img/{proj.id}/pkg_01.png",
            content_type="image/png",
            sha256="e" * 64,
            size_bytes=100,
            width=100,
            height=100,
        )
        coco = {
            "images": [{"id": 1, "file_name": "pkg_01.png", "width": 100, "height": 100}],
            "categories": [{"id": 1, "name": "dent"}],
            "annotations": [
                {"id": 1, "image_id": 1, "category_id": 1, "bbox": [10, 10, 30, 30], "segmentation": [[10, 10]]},
                {"id": 2, "image_id": 1, "category_id": 1, "bbox": [10, 10, 30, 30]},  # duplicate
                {"id": 3, "image_id": 999, "category_id": 1, "bbox": [10, 10, 10, 10]},  # rejected
            ],
        }
        prev = mixed_and_import.preview_labelled_import(proj, fmt="coco", payload=coco)
        self.assertEqual(prev["additions_count"], 1)
        self.assertEqual(len(prev["duplicates"]), 1)
        self.assertEqual(len(prev["rejected"]), 1)
        self.assertTrue(any("segmentation" in w for w in prev["format_loss_warnings"]))

        committed = mixed_and_import.commit_labelled_import(proj, self.trainer, fmt="coco", payload=coco)
        self.assertEqual(committed["boxes_created"], 1)
        self.assertEqual(BoxAnnotation.objects.filter(asset__project=proj).count(), 1)

        rb = mixed_and_import.rollback_labelled_import(proj, self.trainer, import_batch_id=committed["import_batch_id"])
        self.assertEqual(rb["boxes_removed"], 1)
        self.assertEqual(BoxAnnotation.objects.filter(asset__project=proj).count(), 0)

        # Every supported recipe has both a sample and a broken fixture
        for key in ("vision-detection", "audio-classification", "text-classification", "tabular-prediction", "signal-classification", "document-fields", "handwriting-ocr"):
            fx = mixed_and_import.task_sample_and_broken_fixtures(key)
            self.assertIn("sample", fx)
            self.assertIn("broken", fx)


class P2AndResearchTests(TestCase):
    """Master Tasks G01–G07."""

    def setUp(self):
        self.admin = _make_user("g_admin", permissions.APPROVER, superuser=True)
        self.trainer = _make_user("g_trainer", permissions.TRAINER)

    def test_g01_sensor_ingest_dedup_freshness_and_ssrf_guard(self):
        # No source -> Demo data explicitly shown
        no_src = sensors_and_signals.feed_health_status(None)
        self.assertTrue(no_src["demo_data"])

        # SSRF blocked on restricted HTTPS polling
        with self.assertRaises(LifecycleError):
            sensors_and_signals.validate_restricted_poll_url("http://127.0.0.1/metrics")
        with self.assertRaises(LifecycleError):
            sensors_and_signals.validate_restricted_poll_url("https://169.254.169.254/latest")

        feed, token = sensors_and_signals.create_sensor_feed(
            self.trainer, name="Pump Temp", source_id="pump-01", expected_unit="celsius", freshness_seconds=60
        )
        now = datetime(2026, 12, 15, 8, 0, tzinfo=dt_timezone.utc)
        r1 = sensors_and_signals.ingest_https_push(
            "pump-01", bearer_token=token, event_id="ev-1", value=42.5, unit="celsius", recorded_at=now.isoformat()
        )
        self.assertTrue(r1["created"])
        # Duplicate event_id deduplicated
        r2 = sensors_and_signals.ingest_https_push(
            "pump-01", bearer_token=token, event_id="ev-1", value=42.5, unit="celsius", recorded_at=now.isoformat()
        )
        self.assertTrue(r2["duplicate"])
        # Unit mismatch rejected
        with self.assertRaises(LifecycleError):
            sensors_and_signals.ingest_https_push(
                "pump-01", bearer_token=token, event_id="ev-2", value=100.0, unit="fahrenheit", recorded_at=now.isoformat()
            )
        # Stale real feed NEVER substitutes synthetic data
        feed.refresh_from_db()
        stale = sensors_and_signals.feed_health_status(feed, now=now + timedelta(minutes=10))
        self.assertEqual(stale["state"], "stale")
        self.assertFalse(stale["demo_data"])

    def test_g02_signal_windowing_tracks_gaps_and_overlap_groups(self):
        t0 = datetime(2026, 12, 15, 8, 0, tzinfo=dt_timezone.utc)
        readings = [
            {"recorded_at": (t0 + timedelta(seconds=i * 5)).isoformat(), "value": 1.0 + i * 0.1, "label": "normal"}
            for i in range(6)
        ] + [
            # Gap of 5 minutes -> new chronological session
            {"recorded_at": (t0 + timedelta(minutes=5, seconds=i * 5)).isoformat(), "value": 5.0 + i * 0.2, "label": "fault"}
            for i in range(6)
        ]
        res = sensors_and_signals.build_signal_windows(readings, source_id="pump-01", window_size=4, step_size=2, max_gap_seconds=60)
        self.assertEqual(res["gaps_detected"], 1)
        self.assertEqual(len(res["overlap_groups"]), 2)
        self.assertIn("series,t0,t1,t2,t3,label", res["wide_csv"])
        # Overlapping windows in segment 0 stay in train, segment 1 stays in test
        seg0_splits = {w["split"] for w in res["windows"] if w["overlap_group"] == "pump-01-seg-0"}
        seg1_splits = {w["split"] for w in res["windows"] if w["overlap_group"] == "pump-01-seg-1"}
        self.assertEqual(seg0_splits, {"train"})
        self.assertEqual(seg1_splits, {"test"})

    def test_g03_g04_g05_governance_contracts_and_audit_export(self):
        # G03 CER/WER & consented speech
        scores = platform_governance.compute_cer_wer("Batch 42", "Batch 43")
        self.assertGreater(scores["cer"], 0.0)
        self.assertEqual(scores["wer"], 0.5)
        with self.assertRaises(LifecycleError):
            platform_governance.validate_consented_speech_recording({"consent_recorded": False, "speaker_id": "s1", "segments": []})
        ok_sp = platform_governance.validate_consented_speech_recording(
            {"consent_recorded": True, "speaker_id": "spk-1", "segments": [{"start_s": 0.0, "end_s": 1.5, "text": "hello"}]}
        )
        self.assertTrue(ok_sp["consent_recorded"])

        # G04 Face detection vs gated identity recognition
        fd = platform_governance.validate_spatial_task_policy({"task_kind": "face_detection"})
        self.assertFalse(fd["identity_gated"])
        with self.assertRaises(LifecycleError):
            platform_governance.validate_spatial_task_policy({"task_kind": "identity_recognition"})
        id_ok = platform_governance.validate_spatial_task_policy(
            {
                "task_kind": "identity_recognition",
                "consent_verified": True,
                "retention_days": 14,
                "access_policy": "approver_only",
                "bias_review_completed": True,
            }
        )
        self.assertTrue(id_ok["governance_verified"])

        # G05 Versioned plugin contract & admin audit export
        class _GoodPlugin:
            contract_version = "1.0"
            plugin_id = "ext-thermal-v1"
            capabilities = ("import", "runtime")

            def validate_import(self, x):
                return x

            def predict(self, x):
                return x

        self.assertTrue(platform_governance.validate_external_plugin(_GoodPlugin())["valid"])
        audit = platform_governance.build_audit_export(self.admin)
        self.assertEqual(audit["schema_version"], "athena.audit-export/1")

    def test_g06_g07_joint_vs_composed_experiment_and_product_decision(self):
        examples = [
            {"entity_id": f"pkg-{i}", "timestamp": f"2026-12-15T08:{i:02d}:00Z", "image_score": 0.9 if i % 2 else 0.1, "tabular_score": 0.85 if i % 2 else 0.15, "outcome": i % 2}
            for i in range(12)
        ]
        # Include an explicit missingness example
        examples[3]["tabular_score"] = None
        report = multimodal_experiment.run_joint_vs_composed_experiment(examples)
        self.assertIn("image_only", report["metrics"])
        self.assertIn("tabular_only", report["metrics"])
        self.assertIn("composed_rule_f04", report["metrics"])
        self.assertIn("joint_model", report["metrics"])
        self.assertTrue(report["decision_g07"]["keep_tool_composition_independent"])
