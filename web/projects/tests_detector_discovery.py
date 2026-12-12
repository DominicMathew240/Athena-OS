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
        self.assertIn('id="discovery-advanced"', html)
        self.assertIn('id="outcome-templates"', html)
        self.assertIn('name="project_recipe"', html)
        self.assertIn('id="revise-draft"', html)

    def test_home_create_tool_and_documents_fields_recipe_alignment(self):
        user = get_user_model().objects.create_user(username="home-ux-user", password="unused")
        self.client.force_login(user)
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn('data-testid="home-create-tool-link"', html)
        self.assertIn('data-testid="nav-create-tool-link"', html)
        self.assertIn('data-testid="home-resume-card"', html)
        home_js = (Path(__file__).parent / "static" / "projects" / "home.js").read_text()
        self.assertIn('recipeKey: "document-fields"', home_js)
        self.assertIn('href: "/detectors?recipe=fields"', home_js)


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

    def test_finalize_binds_recipe_and_revise_creates_new_draft_safely(self):
        payload = {
            "schema_version": "1.0", "pack": {"id": "custom", "version": "1"},
            "persona": {"role": "operator", "decision_goal": "Read handwritten meter tags", "kpi": None},
            "assets": [{"id": "a1", "type": "meter", "failure_modes": []}],
            "sources": [], "processing": [], "outputs": [],
        }
        created = self.client.post(
            reverse("detector-discovery-drafts"),
            json.dumps({"payload": payload}),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        draft_id = created.json()["draft"]["id"]

        # Revising an unfinalized draft is rejected with 409.
        premature = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "revise"}),
            content_type="application/json",
        )
        self.assertEqual(premature.status_code, 409)

        finalized = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({
                "revision": 1,
                "action": "finalize",
                "payload": {**payload, "review": {"confirmed_by_user": True}},
                "project": {
                    "name": "Meter tag OCR",
                    "modality": "image",
                    "task": "Read handwritten tags",
                    "labels": ["meter_id"],
                    "recipe": "handwriting-ocr",
                },
            }),
            content_type="application/json",
        )
        self.assertEqual(finalized.status_code, 201, finalized.content)
        self.assertEqual(finalized.json()["project"]["recipe"], "handwriting-ocr")

        # Stale revision on revise is rejected with 409.
        stale = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 1, "action": "revise"}),
            content_type="application/json",
        )
        self.assertEqual(stale.status_code, 409)

        revised = self.client.post(
            reverse("detector-discovery-draft", args=[draft_id]),
            json.dumps({"revision": 2, "action": "revise"}),
            content_type="application/json",
        )
        self.assertEqual(revised.status_code, 201, revised.content)
        body = revised.json()
        self.assertNotEqual(body["draft"]["id"], draft_id)
        self.assertEqual(body["draft"]["status"], DetectorSpecificationDraft.EDITING)
        self.assertFalse(body["draft"]["payload"]["review"]["confirmed_by_user"])
        self.assertEqual(body["draft"]["payload"]["extensions"]["revised_from_draft_id"], draft_id)
        self.assertEqual(body["draft"]["payload"]["extensions"]["revised_from_revision"], 2)
        self.assertEqual(body["revised_from"]["draft_id"], draft_id)
        # Original finalized draft and immutable revision remain untouched.
        original = DetectorSpecificationDraft.objects.get(pk=draft_id)
        self.assertEqual(original.status, DetectorSpecificationDraft.FINALIZED)
        self.assertEqual(original.revision, 2)
        self.assertEqual(DetectorSpecificationRevision.objects.filter(draft_id=draft_id).count(), 1)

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



class DetectorDiscoveryDemoHonestyTests(TestCase):
    def test_page_and_script_label_simulation_not_live(self):
        user = get_user_model().objects.create_user(username="discovery-honesty", password="unused")
        self.client.force_login(user)
        response = self.client.get(reverse("detector-discovery"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Simulated · not connected", html)
        self.assertIn("Simulated scene · 0/3 zones · 0 modalities · not connected", html)
        self.assertIn("not live equipment", html.lower())
        script = (Path(__file__).parent / "static" / "projects" / "detector-discovery.js").read_text()
        self.assertIn("Simulation · no data source connected", script)
        self.assertIn("example only — not applied", script)
        self.assertNotIn("Math.random()", script)
        self.assertNotIn("5–7 DAY WINDOW", script)
        self.assertNotIn("delta-T callouts", script)
        self.assertIn("Normal", script)
        self.assertIn("Missing data", script)


class DetectorDiscoverySimulationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="discovery-sim", password="unused")
        self.client.force_login(self.user)

    def test_simulation_endpoint_returns_synthetic_provenance(self):
        url = reverse("detector-discovery-simulation")
        response = self.client.get(url, {"scenario": "plant_room_pump", "state": "unusual"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["mode"], "simulation")
        self.assertEqual(data["provenance"], "simulated")
        self.assertEqual(data["scenario_id"], "plant_room_pump")
        self.assertEqual(data["state"], "unusual")
        self.assertTrue(data["points"])
        self.assertIn("not a measurement", data["disclaimer"].lower())

    def test_simulation_list_and_unknown_state(self):
        url = reverse("detector-discovery-simulation")
        listed = self.client.get(url, {"list": "1"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["provenance"], "simulated")
        self.assertTrue(listed.json()["scenarios"])
        missing = self.client.get(url, {"scenario": "nope", "state": "normal"})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["provenance"], "simulated")

    def test_simulation_requires_auth(self):
        self.client.logout()
        response = self.client.get(reverse("detector-discovery-simulation"))
        self.assertIn(response.status_code, (302, 401, 403))

class DetectorDiscoveryD02SourceChoiceTests(TestCase):
    """D02: plain-language source choices — Aina create/resume without technical fields."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="aina-d02", password="unused")
        self.client.force_login(self.user)

    def test_page_exposes_plain_language_source_choices(self):
        response = self.client.get(reverse("detector-discovery"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('id="source-choices"', body)
        self.assertIn("Not sure yet — I will ask my technician", body)
        self.assertIn("Sensors send readings over the internet", body)
        self.assertIn("Another system posts numbers as JSON", body)
        self.assertIn("does not connect equipment", body)
        self.assertIn("Technical protocol names (optional)", body)

    def test_script_wires_simulation_api_and_source_map(self):
        script = (Path(__file__).parent / "static" / "projects" / "detector-discovery.js").read_text()
        self.assertIn("/api/detector-discovery/simulation", script)
        self.assertIn("refreshSimulation", script)
        self.assertIn("SOURCE_PLAIN", script)
        self.assertIn("applySourceChoice", script)
        self.assertIn("provenance !== 'simulated'", script)
        self.assertIn("server seed", script)

    def test_script_persists_source_choice_and_keyboard(self):
        script = (Path(__file__).parent / "static" / "projects" / "detector-discovery.js").read_text()
        self.assertIn("source_choice", script)
        self.assertIn("connector_plan", script)
        self.assertIn("bindSourceChoiceKeyboard", script)
        self.assertIn("not_connected", script)
        # unknown is a valid planning choice — do not force technical data-in
        self.assertNotIn("m.push('data in')", script)

    def test_aina_saves_and_resumes_unknown_without_technical_fields(self):
        """D02 done: create/resume draft with unknown source; no technical protocol fields."""
        url = reverse("detector-discovery-drafts")
        payload = {
            "schema_version": "1.0",
            "pack": {"id": "custom", "version": "1"},
            "persona": {
                "role": "Facilities lead",
                "decision_goal": "Notice unusual pump readings before calling a technician",
                "kpi": None,
            },
            "assets": [{"id": "a1", "type": "Chiller plant", "failure_modes": [], "observables": []}],
            "sources": [{
                "id": "s1",
                "asset_ids": ["a1"],
                "type": "not decided yet",
                "modality": "unknown",
                "protocol": "unknown",
                "capability_status": "planned",
                "connection_status": "not_connected",
            }],
            "processing": [],
            "outputs": [{"id": "o1", "type": "Alert a person", "owner": "Facilities lead", "capability_status": "planned"}],
            "review": {"confirmed_by_user": False},
            "extensions": {
                "source_choice": "unknown",
                "connector_plan": {
                    "id": None,
                    "status": "unknown",
                    "connected": False,
                    "accepts_credentials": False,
                },
            },
        }
        created = self.client.post(url, json.dumps({"payload": payload}), content_type="application/json")
        self.assertEqual(created.status_code, 201, created.content)
        body = created.json()["draft"]["payload"]
        self.assertEqual(body["extensions"]["source_choice"], "unknown")
        self.assertFalse(body["extensions"]["connector_plan"]["connected"])
        self.assertEqual(body["sources"][0]["protocol"], "unknown")
        self.assertNotIn("password", json.dumps(body).lower())

        listed = self.client.get(url)
        self.assertEqual(listed.status_code, 200)
        drafts = listed.json()["drafts"]
        self.assertTrue(drafts)
        resumed = drafts[0]["payload"]
        self.assertEqual(resumed["extensions"]["source_choice"], "unknown")
        self.assertEqual(resumed["sources"][0]["connection_status"], "not_connected")


class MqttTlsConnectorStubTests(TestCase):
    """MQTT-TLS connector stub: describe only; refuse credentials; never live."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="mqtt-stub", password="unused")
        self.client.force_login(self.user)
        self.url = reverse("connector-mqtt-tls")

    def test_get_describes_stub_without_live_claims(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], "mqtt_tls")
        self.assertFalse(data["connected"])
        self.assertFalse(data["live"])
        self.assertFalse(data["accepts_credentials"])
        self.assertEqual(data["provenance"], "stub")
        self.assertIn("does not connect", data["disclaimer"].lower())
        # GET may list refused field names; it must not carry secret values
        self.assertNotIn("should-never-store", json.dumps(data).lower())
        self.assertIn("password", data["refuses_secret_fields"])

    def test_post_without_secrets_returns_not_implemented(self):
        response = self.client.post(
            self.url,
            json.dumps({"broker_host": "example.invalid", "port": 8883, "topic": "plant/pump"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 501)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertFalse(data["connected"])
        self.assertEqual(data["error"], "not_implemented")
        self.assertEqual(data["provenance"], "stub")

    def test_post_with_credentials_is_rejected(self):
        response = self.client.post(
            self.url,
            json.dumps({"broker_host": "example.invalid", "password": "should-never-store"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "credentials_not_accepted")
        self.assertFalse(data["connected"])
        # Response must not echo the secret
        self.assertNotIn("should-never-store", response.content.decode())

    def test_requires_auth(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertIn(response.status_code, (302, 401, 403))

