import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .detector_discovery import PACKS, validate_discovery_payload
from .models import DetectorSpecificationDraft, DetectorSpecificationRevision


class DetectorDiscoveryContractTests(TestCase):
    def test_four_industry_packs_share_one_catalog(self):
        self.assertEqual(set(PACKS), {"building_operations", "solar", "agriculture", "manufacturing", "oil_and_gas", "custom"})
        self.assertEqual(PACKS["solar"]["suggestions"][0]["status"], "planned")

    def test_draft_accepts_unknowns_but_rejects_secret_like_fields(self):
        payload = {
            "schema_version": "1.0",
            "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "", "decision_goal": "", "kpi": None},
            "assets": [], "sources": [], "processing": [], "outputs": [],
        }
        cleaned = validate_discovery_payload(payload, final=False)
        self.assertEqual(cleaned["persona"]["role"], "")
        payload["sources"] = [{"id": "s1", "credential": "never-store-this"}]
        with self.assertRaises(ValueError):
            validate_discovery_payload(payload, final=False)

    def test_finalization_requires_confirmed_asset_context_and_nonempty_decision(self):
        payload = {
            "schema_version": "1.0",
            "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        with self.assertRaises(ValueError):
            validate_discovery_payload(payload, final=True)
        payload["review"] = {"confirmed_by_user": True}
        self.assertEqual(validate_discovery_payload(payload, final=True)["review"]["confirmed_by_user"], True)


class DetectorDiscoveryPageTests(TestCase):
    def test_finalization_form_collects_and_submits_project_details(self):
        user = get_user_model().objects.create_user(username="discovery-page-user", password="unused")
        self.client.force_login(user)
        response = self.client.get(reverse("detector-discovery"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for field in ("project_name", "project_modality", "project_task", "project_labels"):
            self.assertIn(f'name="{field}"', html)
        for field in ("data_modality", "source", "sampling", "protocol", "kpi"):
            self.assertIn(f'name="{field}"', html)
        self.assertIn('id="protocol-hint"', html)
        self.assertIn('/static/projects/detector-discovery.js', html)
        script = (Path(__file__).parent / "static" / "projects" / "detector-discovery.js").read_text()
        self.assertIn("const project=collectProject()", script)
        self.assertIn("hydrate(payload,existing.project_details||{})", script)
        self.assertIn("project_details", script)
        self.assertIn("other:'custom'", script)
        self.assertIn("and improve ${f.kpi.value}", script)
        self.assertIn("show ${f.sampling.value}", script)
        self.assertIn("describe the camera and numerical sources and their interfaces separately", script)
        self.assertIn("identify the source interface or transport", script)
        self.assertNotIn("Finalizing creates an immutable specification revision only. It does not create a project", html)


class DetectorDiscoveryPersistenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="discovery-user", password="unused")
        self.client.force_login(self.user)

    def test_save_draft_and_finalize_create_immutable_revision(self):
        url = reverse("detector-discovery-drafts")
        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        response = self.client.post(url, json.dumps({"payload": payload}), content_type="application/json")
        self.assertEqual(response.status_code, 201, response.content)
        draft_id = response.json()["draft"]["id"]
        finalize = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "finalize", "payload": {**payload, "review": {"confirmed_by_user": True}}}),
            content_type="application/json",
        )
        self.assertEqual(finalize.status_code, 200, finalize.content)
        self.assertEqual(DetectorSpecificationDraft.objects.get(pk=draft_id).revision, 2)
        self.assertEqual(DetectorSpecificationRevision.objects.filter(draft_id=draft_id).count(), 1)
        stale = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "save", "payload": payload}), content_type="application/json",
        )
        self.assertEqual(stale.status_code, 409)

    def test_save_and_resume_preserves_project_setup_details(self):
        url = reverse("detector-discovery-drafts")
        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        project = {"name": "Pump room review", "modality": "video", "custom_modality": "",
                   "task": "Find visible leaks", "labels": ["leak", "corrosion"]}
        created = self.client.post(url, json.dumps({"payload": payload, "project": project}), content_type="application/json")
        self.assertEqual(created.status_code, 201, created.content)
        draft_id = created.json()["draft"]["id"]
        self.assertEqual(created.json()["draft"]["project_details"], project)

        changed_project = {**project, "name": "Pump room survey", "labels": ["leak"]}
        saved = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "save", "payload": payload, "project": changed_project}),
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        resumed = self.client.get(reverse("detector-discovery-draft", args=[draft_id]))
        self.assertEqual(resumed.json()["draft"]["project_details"], changed_project)

    def test_confirmed_specification_can_create_and_link_a_project_atomically(self):
        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        created = self.client.post(
            reverse("detector-discovery-drafts"), json.dumps({"payload": payload}), content_type="application/json"
        )
        draft_id = created.json()["draft"]["id"]
        payload["review"] = {"confirmed_by_user": True}
        response = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "finalize", "payload": payload,
                        "project": {"name": "Pump inspection", "modality": "image", "task": "Detect visible anomaly",
                                    "labels": ["hotspot"]}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        from .models import Project
        project = Project.objects.get(pk=response.json()["project"]["id"])
        self.assertEqual(project.labels, ["hotspot"])
        draft = DetectorSpecificationDraft.objects.get(pk=draft_id)
        self.assertEqual(draft.project_id, project.id)
        revision = DetectorSpecificationRevision.objects.get(draft=draft)
        self.assertEqual(revision.project_id, project.id)
        self.assertEqual(revision.payload["review"]["confirmed_by_user"], True)

    def test_invalid_project_input_does_not_finalize_or_create_revision(self):
        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        created = self.client.post(
            reverse("detector-discovery-drafts"), json.dumps({"payload": payload}), content_type="application/json"
        )
        draft_id = created.json()["draft"]["id"]
        payload["review"] = {"confirmed_by_user": True}
        response = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "finalize", "payload": payload,
                        "project": {"name": "", "modality": "image", "task": "Detect visible anomaly",
                                    "labels": ["hotspot"]}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        draft = DetectorSpecificationDraft.objects.get(pk=draft_id)
        self.assertEqual(draft.status, DetectorSpecificationDraft.EDITING)
        self.assertEqual(draft.revision, 1)
        self.assertFalse(DetectorSpecificationRevision.objects.filter(draft=draft).exists())

    def test_project_creation_failure_rolls_back_finalization_and_revision(self):
        from unittest.mock import patch
        from .models import Project

        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Prioritize inspection", "kpi": None},
            "assets": [{"id": "a1", "type": "pump", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        created = self.client.post(
            reverse("detector-discovery-drafts"), json.dumps({"payload": payload}), content_type="application/json"
        )
        draft_id = created.json()["draft"]["id"]
        payload["review"] = {"confirmed_by_user": True}
        with patch("projects.detector_discovery_views.Project.objects.create", side_effect=RuntimeError("forced create failure")):
            response = self.client.post(
                reverse("detector-discovery-draft", args=[draft_id]),
                json.dumps({"revision": 1, "action": "finalize", "payload": payload,
                            "project": {"name": "Pump inspection", "modality": "image",
                                        "task": "Detect visible anomaly", "labels": ["hotspot"]}}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 500, response.content)
        draft = DetectorSpecificationDraft.objects.get(pk=draft_id)
        self.assertEqual(draft.status, DetectorSpecificationDraft.EDITING)
        self.assertEqual(draft.revision, 1)
        self.assertIsNone(draft.project_id)
        self.assertFalse(DetectorSpecificationRevision.objects.filter(draft=draft).exists())
        self.assertFalse(Project.objects.exists())

    def test_other_users_cannot_read_or_finalize_draft(self):
        draft = DetectorSpecificationDraft.objects.create(created_by=self.user, payload={})
        stranger = get_user_model().objects.create_user(username="discovery-stranger", password="unused")
        self.client.force_login(stranger)
        url = reverse("detector-discovery-draft", args=[draft.id])
        self.assertEqual(self.client.get(url).status_code, 404)
        response = self.client.post(url, json.dumps({"revision": 1, "action": "finalize", "payload": {}}),
                                   content_type="application/json")
        self.assertEqual(response.status_code, 404)
        draft.refresh_from_db()
        self.assertEqual(draft.status, DetectorSpecificationDraft.EDITING)
        self.assertFalse(DetectorSpecificationRevision.objects.filter(draft=draft).exists())
