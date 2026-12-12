# Athena OS — Visual AI Builder: product and implementation roadmap

Date: 11 December 2026 | Status: proposed, not implemented | Audience: product, design and engineering

Baseline: local `main` at `04aa0ba` (`fix(landing): restore light-theme CTA and footer contrast`), `RELEASE_VERSION = "1.13.0"` (`web/athena_web/settings.py`), with only this roadmap and its companion [agent prompt](2026-12-11-visual-ai-builder-agent-prompt.md) untracked at inspection. Whole-codebase static review plus verified non-browser baseline checks executed on 11 December 2026 (`ruff check sdk/python cli examples tests` passed; `pytest -q` 171 passed; in `web/` via `.venv-web/bin/python` with `DJANGO_DEBUG=1` and `ATHENA_DATA_HOME` scratch dir: `manage.py makemigrations --check --dry-run` no changes, `manage.py check` 0 issues, and 232 tests OK across 9 focused Django modules listed in §10). Not executed in this pass: full `projects` suite (2,405 `test_*` methods across 83 `web/projects/test*.py` files), Playwright browser smoke (`web/scripts/run_browser_smoke.sh`), live server/screenshots, real equipment tests, or a real-user usability study. This plan complements [sensor/training implementation](2026-12-10-sensor-training-detector-implementation.md) and does not supersede its safety or connector gates.

## 1. Product decision

Athena OS should feel like building a website, except the user builds an AI-powered tool. Start with the **outcome**, not the technology. The user selects a template, adds examples, teaches Athena, arranges a screen, tests it and publishes an approved tool. Athena handles compatible configuration behind the scenes. An expert can still access all relevant controls.

**Do not build a generic node graph as the default.** A free-form graph forces beginners to learn data types, routing and execution. Use a constrained, visual sequence of outcome-specific blocks with a live screen preview; offer more advanced composition only when evidence warrants it. Dragging is helpful for arranging screen widgets; it is not required for every operation. Click-to-add and keyboard controls are equally important.

## 2. Whole-codebase audit and file ownership

Codebase inspection covered root config/CI, `sdk/`, `cli/`, `contracts/`, `examples/`, `scripts/`, `tests/`, `docs/`, and `web/`. Observed source paths below are inspected areas, not blanket permission to edit. The implementing agent must open and verify every affected file and contract before editing it.

### Repository boundaries (keep separate)

| Area | Observed in repository | Boundary rule for Visual AI Builder |
|---|---|---|
| `sdk/python/athena_sdk/`, `cli/athena_cli/`, `contracts/v1/`, `examples/` | Versioned Pydantic contracts (`contracts/v1/*.schema.json`), `EvaluationHarness`, `FolderDropConnector`, `HttpPushConnector`, `AthenaConsoleSink`, CLI (`validate-contracts`, `run-example`, `run-audio-example`, `knowledge`), domain packs (`solar_thermal_pack.py`, `acoustic_condition_pack.py`), adapters (`yolo_adapter.py` with AGPL-3.0 §13 notice, `audio_noise_adapter.py`). | Keep SDK/CLI/contract schemas decoupled from web UI work (`ruff` + `pytest` + schema sync gate in `.github/workflows/ci.yml`). Do not conflate SDK `FolderDropConnector`/`HttpPushConnector` with web `mqtt_tls_connector.py` or `live_rtsp.py`. |
| `web/athena_web/` | `settings.py` (`RELEASE_VERSION = "1.13.0"`, strict `SECURE_CSP` with `default-src 'none'`, `script-src 'self'`, `style-src 'self'`, SQLite WAL / optional S3, `TRAINING["BACKENDS"]`, `AUTOLABEL`, `VISION`), `version.py`, `urls.py`. | No inline scripts/styles or external CDN origins. Preserve production security defaults and `RELEASE_VERSION` single source of truth. |
| `web/projects/management/commands/` | Isolated workers: `autolabel_worker`, `train_worker`, `inference_worker`, `operation_worker`, `operation_supervisor`, `athena_roles`, `cleanup_operation_recordings`. | Web process never imports `torch` or runs long training/inference loops inline; preserve queue/lease/heartbeat boundaries. |

### Web console surfaces (`web/projects/` unless noted)

| Existing surface | Observed evidence | Change direction / verified caveats |
|---|---|---|
| `templates/projects/_sidebar.html`, `app_base.html`, `static/projects/tokens.css`, `theme.js`, `app.js`, `ui_common.js` | Shared shell (`a-shell`, `a-main`, `a-wrap`, `a-pagehead`), light/dark `tokens.css` (`athena-theme` in `localStorage`), self-hosted fonts, Lucide inline SVG icons (`athena_ui.py`), role gating (`Athena.can`, `data-needs`). Sidebar pins `nav-*-link` `data-testid`s and `aria-current="page"`. | Make creation outcome-first while preserving pinned `data-testid`s, shell classes, theme parity, and existing routes (`/`, `/detectors`, `/detectors/discover`, `/operations`, `/inspect/new`, `/inspections`, `/settings/ai`, `/access`, `/docs`). |
| `templates/projects/home.html`, `static/projects/home.js`, `vision_pages.py` | Home starts with `01 Ask in your own words` (`#ask-form` -> `/inspect/new`), `AI model` status + stats, `02 Ready-made inspections` (includes `template-card-detectors` -> `/detectors`), `03 What do you want Athena to learn?` (`#home-outcome-tabs` with 7 keys -> `/detectors?recipe=<key>`), `04 Recent inspections`. **Observed mismatch:** `HOME_OUTCOMES.documents` in `home.js` links to `/detectors?recipe=documents` (`text-classification` in `console.js`) while its copy describes `document-fields` (`fields`). | Make home offer one clear `Create a tool` + `Resume` card alongside inspections and `People counting drafts`. Fix the `documents` vs `fields` recipe link/copy mismatch and derive availability from `GET /api/recipes` rather than drift-prone static copy. |
| `templates/projects/detector_discovery.html` (312L), `static/projects/detector-discovery.js` (1,151L), `tailwind-detector.css` | Five steps: Role & goal, Asset & failure, Environment & sensors, Data in/out, Generate HUD. Uses Tailwind CSS (`npm --prefix web run build:detector-discovery`) + `detector-discovery.css`. Shows protocol wiring, `System Context JSON`, and simulated scene (`Claude Sonnet 5.5 · simulated, not called`; `/api/hud/stream` and `cmms.example/api/work-orders` appear only as example config strings in `PROTO`). **Observed gap:** `collectProject()` sends `name/modality/custom_modality/task/labels` without `recipe`. Also `challenge_vehicles.html` (`/challenges/vehicles`) is a separate Tailwind Challenge 02 planning surface. | Make discovery a short outcome-first template picker; move protocol wiring, JSON, and simulated AI-preview selector into Advanced. Send `recipe` in `project` on finalize so non-vision projects bind the selected recipe cleanly. Keep `simulation` and `mqtt_tls` honesty banners intact. |
| `detector_discovery.py`, `detector_discovery_views.py`, `urls.py`, `models.py` | Owner-scoped `DetectorSpecificationDraft` CRUD, optimistic `revision` check (`409`), atomic `finalize` with `ProjectCreateForm` and immutable `DetectorSpecificationRevision`; `project` creation is optional (`default_recipe_for` only defaults `image` -> `vision-detection`). `/api/detector-discovery/catalog` is suggestion-only. | Preserve server validation and create/link exactly one `Project` on finalize; add explicit revise-into-new-draft behavior instead of mutating finalized revisions. |
| `templates/projects/console.html` (501L), `static/projects/console.js` (7,460L), `static/projects/console.css` (1,069L) | **Note:** `console.html` defines its own HTML shell (not `{% extends "app_base.html" %}`) while including `_sidebar.html`. `console.js` already implements `.paged` single-panel switching (`PANEL_ORDER`: `checklist-panel`, `labels-panel`, `image-assets-panel`, `audio-assets-panel`, `document-assets-panel`, `dataset-panel`, `doc-compare-panel`, `train-panel`, `apps-panel`), `renderOverview` (`next-step` + 4 `project-counts`), `checklistSteps`, and `PROJECT_RECIPES` synced with `GET /api/recipes`. **Observed gaps:** project list and open workspace share `/detectors`; `renderOverview`/`renderChecklist` work only for `project.modality === "image"` (non-image recipes hit `"No labelling tools yet"` in `renderChecklist` even when `available=True`); `console.js:7090` still marks OCR check screens `"soon"`. | Split or stage the open-project experience cleanly into **Build \| Examples \| Teach \| Test \| Use** with one primary next action; progressively modularize `console.js` rather than rewriting from scratch; extend overview/stage resolution to every available recipe via server-derived readiness rather than image-only JS checks. |
| `views.py`, `autolabel_views.py`, `dataset_views.py`, `datasets/health.py`, `datasets/service.py`, `datasets/generic.py` | `Project`, `Asset`, `BoxAnnotation`, `AutoLabelJob` (SAM + CLIP worker), `AssetAnnotation` (generic), `DatasetVersion`/`DatasetImage`/`DatasetEntry`, `ExportEvent`. `POST /api/projects/<id>/assets/<asset_id>/negative` (`project_asset_negative`) already marks verified empty negatives for box-detection; `GET /api/projects/<id>/datasets/health` already reports per-label counts, held-out checks, and `dhash-9x8` near-duplicates for images. | Reuse `project_asset_negative` and `datasets/health` in the Examples/Readiness UX instead of inventing parallel endpoints. Note `datasets/health` currently returns 400 for generic-dataset modalities. |
| `training/lifecycle.py`, `training_views.py`, `results_views.py`, `feedback_views.py`, `feedback_import.py`, `training/report.py`, `training/operating_points.py`, `training/comparison.py` | 7 `BUILTIN_RECIPES` (all `available=True`: `vision-detection`, `audio-classification`, `handwriting-ocr`, `tabular-prediction`, `text-classification`, `signal-classification`, `document-fields`) and 7 registered backends (5 builtin + `dfine-coco` + `ocr-trocr` in `settings.TRAINING`). `training/readiness` and `training/runs` support `snapshot: "latest"` one-click runs across teachable recipes (refusing `document-fields`). `results_views.model_results_plain` returns held-out per-label counts + false-alarm/missed asset IDs (or `non_vision: True`). `feedback_views` pulls check-screen corrections as `Needs-review` boxes. **Observed gap:** `GET /api/projects/<id>/training/backends` still returns 404 for non-image projects. | Keep canonical lifecycle, worker heartbeat/cancel/recovery, `TrainingRun`/`ModelVersion` immutability, and explicit approval/rollback. Wire `results/plain` and `feedback_views` cleanly into the Test and Improve stages; address `training/backends` recipe-awareness per T06 of the sensor plan when expanding non-image UI. |
| `templates/projects/checkscreen_builder.html`, `checkscreen_builder.js` (791L), `checkscreen.html`, `checkscreen.js`, `checkscreen_core.js`, `inference_pages.py`, `inference_views.py`, `inference/schema.py`, `inference/service.py` | Builder shows 4 interactive stage cards (`input`, `model`, `findings`, `decision`), unsaved-form vs saved-preview badge, server `render_preview`, `suggested_threshold`/`confidence_wording`, and real `Try it` run (`ObservationRecord`). Restricted to `project.modality == "image"`, serving both `boxes` and `handwriting-ocr` (`text`). **Crucial constraint:** `inference/schema.py` validates strict `CONFIG_KEYS` (`task_title`, `accepted_inputs`, `displayed_labels`, `confidence_threshold`, `status_texts`, `decision_controls`, `human_review_required`, plus server-set `output`) and rejects unknown keys; `InferenceApp` has no persisted layout/widget-order/notes schema yet. | UX-04 must stay within existing 4 stage cards and validated `CONFIG_KEYS`. UX-05 may add reorder/add/remove/notes persistence **only** alongside an audited additive `schema.py` + `service.py` + `checkscreen.js` + `checkscreen.html` renderer parity change and migration/tests. |
| `templates/projects/operations.html`, `operation_views.py`, `operation_preflight.py`, `live_rtsp.py`, `static/projects/operation-*.js`, `replay-surface.js`, `twin-viewer.bundle.js` | Private owner-scoped `Site`, `OperationSource`, `Operation`, `OperationDraft`, `OperationDraftVersion`, `OperationReleaseBundle`, `OperationExecution`, `OperationTrainingJob`, `SourceCredential` (Fernet), and allowlisted single-JPEG `live_rtsp` preview. | Reuse as specialist operation modules (UX-09). Keep private scope, honest limits (no continuous live counting, no operator boards yet), and replay/draft safety intact. |
| `simulation.py`, `mqtt_tls_connector.py` | `GET /api/detector-discovery/simulation` serves bounded `plant_room_pump` states (`normal`, `unusual`, `missing`) with `provenance: "simulated"`. `GET/POST /api/connectors/mqtt-tls` is a planning stub (`400 credentials_not_accepted` / `501 not_implemented`). | Never bypass stub/simulation provenance checks or collect secrets through discovery. Follow [2026-12-10 sensor plan](2026-12-10-sensor-training-detector-implementation.md) (`S01`–`S06`, `SIM02`) for real sensor work. |
| `tests_workflow_discoverability.py`, `tests_shared_navigation.py`, `tests_operator_wording.py` | Existing tests pin sidebar `data-testid`s, `a-shell`/`a-main`/`a-wrap`/`a-pagehead`, `aria-current="page"`, `People counting drafts` + `template-card-detectors` on `/`, `operations-relationship` on `/operations`, `/docs` sections, and non-jargon error copy. | Preserve old URLs, access boundaries, and pinned test IDs; update test expectations only alongside explicit, justified IA changes. |

Repository conventions reminder: no `AGENTS.md` or `CLAUDE.md` exists at repo root; design and process rules live in `PRODUCT.md`, `ROADMAP.md`, `docs/design/DESIGN.md`, `docs/design/2026-11-20-multimodal-platform-design.md`, and `docs/design/journey-map.md`. When Tailwind classes in `detector_discovery.html` or `challenge_vehicles.html` change, rebuild `detector-discovery-tailwind.css` via `npm --prefix web run build:detector-discovery`.

## 3. External design benchmark (official documentation)

| Reference | Pattern to learn | Athena adaptation |
|---|---|---|
| [Webflow Add panel](https://help.webflow.com/hc/en-us/articles/33961270096659-The-Add-panel) and [canvas](https://help.webflow.com/hc/en-us/articles/33961319255059-Webflow-canvas-overview) | Categorized components; click or drag; direct preview. | A small purpose-specific palette: picture, result, count, review, notes; drag only supported widgets. |
| [Webflow Navigator](https://help.webflow.com/hc/en-us/articles/33961320786451-Navigator) | Selection, hierarchy and property editing stay synchronized. | Selected widget gets an inline outline and concise property sheet; accessible ordered list alternative. |
| [Roboflow Workflows](https://docs.roboflow.com/workflows) | Template or blank canvas, connected blocks, browser test, deployment. | Curated AI workflows with test/preview first; restrict to supported block combinations. |
| [Google Teachable Machine](https://target.teachablemachine.withgoogle.com/) | Examples -> train -> export. | Teach by showing examples, not by choosing architectures; review errors before approval. |

Borrow interaction principles, not layouts, branding, assets or exact proprietary interfaces. These sources describe product behavior, not evidence that Athena's users will succeed; validate locally.

## 4. Information architecture

Global navigation: **Home · My tools · Templates · Inspections · Settings · Help** (proposed labels; retain underlying routes `/`, `/detectors`, `/detectors/discover`, `/inspections`, `/settings/ai`, `/access`, `/docs` and pinned `data-testid`s until tests/docs are intentionally updated together). Operations remain accessible through My tools and relevant templates, with the legacy `People counting` nav entry (`nav-operations-link`) and Home `People counting drafts` shortcut retained until equivalent discoverability is verified. Settings houses AI model, access (admin-only), and technical integration with permission-aware visibility. Home has one primary Create a tool action, a Resume card, and outcome cards. Existing quick photo inspection (`/inspect/new`) stays a separate shortcut, not a required training step.

Project workspace: **Build \| Examples \| Teach \| Test \| Use**. One project identity throughout. Each tab shows one primary next action; status remains visible. Build combines goal, source and screen arrangement. Teach covers readiness + run; Test covers held-out results and real test preview, including false alarms/misses; Use covers explicit approval and permitted release/run/monitoring. Advanced settings stay contextual to the selected block, not a parallel project.

### Desktop wireframe (original concept)

```text
< My tools       Packaging checker         Draft • Saved      [Test] [Use tool]
 Build     Examples ✓     Teach •     Test ○     Use ○
+----------------+-----------------------------------+------------------+
| ADD TO SCREEN  | YOUR TOOL                         | SELECTED: Result |
| + Picture      | +-------------------------------+ | Title [Result]   |
| + Result       | | Drop a picture here           | | Show boxes [on]  |
| + Review       | +-------------------------------+ | Labels [Choose]  |
| + Notes        | | Result     [example image]    | | [More options]   |
|                | | Is this correct?   Yes / No   | |                  |
| Tool steps     | +-------------------------------+ |                  |
| 1 Picture      | Sample preview • Not a live run   |                  |
| 2 Find damage  |                                   |                  |
| 3 Human review |                                   |                  |
+----------------+-----------------------------------+------------------+
 Next: Add examples of normal and damaged packaging                 [Add]
```

Mobile: single column with Build/Preview toggle, add via button, properties in sheet; no horizontal scrolling or drag-only actions. User can move items via up/down buttons. Desktop three-pane layout only when width allows. Do not render code or schema by default.

## 5. Template and capability contract

Start with one working vertical slice: **Find objects or defects in pictures** (`vision-detection`). Example choices: packaging damage, visible equipment damage, count items in a still picture (not temporal counting). Reuse the image detection recipe only when registered, eligible, and authorized. Other cards reflect real code status: people counting from video (existing private operation workflow, capability-gated), read handwriting (`handwriting-ocr`, `ocr-trocr` — note TrOCR base weights remain licence-unverified in `docs/LICENSE_AUDIT.md`, and OCR check screens are currently text-output only), check document table fields (`document-fields`, rule-based validation + version comparison, no model training), classify sound/text/tables/signals (`audio-classification`, `text-classification`, `tabular-prediction`, `signal-classification` — backend-ready for snapshot/training, currently lacking per-recipe check screens and full `console.js` overview parity), and sensor monitoring (planned until `S01`–`S06` are implemented and verified). Do not show a template as working merely because a modality or suggestion exists.

Proposed catalog entry: stable `template_id`, version, user-facing title, icon, intent, compatible `modality` / `recipe` (must match `tasks.BUILTIN_RECIPES` and `ProjectCreateForm.clean_recipe`), ordered allowed block IDs, required inputs, preview kind, capability reason and next action. Server resolves entitlement/permissions, recipe/backend readiness, dependencies, actual source status and release policy. Client displays human language; cannot unlock capabilities. Dynamic status: Ready / Needs examples / Needs setup / Not available yet / Unknown. Data-driven examples are explicitly synthetic; use actual test results only on real run success.

### Visual block composition

Separate workflow semantics from screen layout. A valid image workflow is Input -> Find items -> Show results -> Human review. Workflow slots are fixed/required where needed. Screen widget order/add/remove may change **only** after `inference/schema.py` (`CONFIG_KEYS`, `validate_config`), `inference/service.py`, and `checkscreen.html` / `checkscreen.js` support rendering and validating that layout; otherwise disable unsupported drops and explain why. Never permit removing mandatory human review protections or changing the approved model implicitly. Blocks reference canonical project/model/app IDs. No code execution from block configuration, unvalidated expressions, arbitrary webhooks or credentials in browser history. One selected block at a time; properties validated on save. Undo/redo for unsaved layout, keyboard add/reorder, drag and drop preview with insert target. Provide empty, loading, permission, failed, and conflict states.

## 6. Data and state architecture

```text
Template + goal -> existing DetectorSpecificationDraft -> confirmed Project (with recipe)
      -> reviewed Assets / verified negatives / annotations -> frozen DatasetVersion -> TrainingRun
      -> evaluated ModelVersion -> approved model -> InferenceApp / check screen
      -> ObservationRecord -> FeedbackRecord / ReviewDecision -> FeedbackImport -> new DatasetVersion
```

Use canonical APIs under `/api/projects/<id>/`: `assets`, `assets/<id>/negative`, `datasets/health`, `datasets/readiness`, `datasets`, `training/readiness`, `training/runs`, `models`, `models/<id>/results/plain`, `inference/apps` (with `/preview`, `/run`, `/observations`, `/feedback`, `/decision`), and `feedback/corrections`. Do not invent parallel dataset or model records. Inspect exact request/response schemas and `@access(...)` permission checks. Operation-specific sources and releases use existing `/api/operation-*` endpoints, not image app shortcuts. A project workflow read model can aggregate server-derived state with stable stage codes, blocker codes and next action; first attempt composition of current APIs, adding a narrowly scoped endpoint only if needed. Use pessimistic server confirmation for publish, model approval and destructive edits. Autosave discovery drafts debounced with `revision`/dirty status, last saved timestamp, retry, and `409` conflict resolution; never overwrite newer changes. For `InferenceApp` layout persistence (UX-05), add an additive versioned schema key/field only after renderer/schema review; keep legacy apps readable and any migration reversible.

Distinguish local draft preview / saved preview / actual test (`try`) / live release. Do not claim an unimplemented layout, connector or publish operation has been persisted. Source simulation on zero connected sources (`GET /api/detector-discovery/simulation`) remains clearly labeled `provenance: "simulated"`; never replaces real stale values, trains production silently or dispatches alerts. Preserve frozen snapshots, role checks, approval and audit records. Model recommendations (`suggested_threshold`, `confidence_wording`) must not alter the bound model or threshold without user save/confirmation.

## 7. Beginner journeys (hypothetical personas)

**Mei, packaging SME owner:** Create tool -> Find damage in pictures -> name -> add normal and damaged examples -> mark objects and explicitly mark verified empty frames (`assets/<id>/negative`) -> readiness + `datasets/health` explain missing cases or near-duplicates -> Teach (`snapshot: "latest"` with compatible defaults) -> compare held-out test examples -> review false alarms and missed damage (`results/plain`) -> create/arrange approved check screen -> authorized publication/use. If no worker is ready, offer save/resume and clearly labeled demo, never pretend training succeeded.

**Aina, farm owner:** choose Monitor pump -> preview demo readings with `No source connected` (`provenance: "simulated"`) -> Connect a sensor / Ask a technician -> save draft with `source_choice: "unknown"` and no technical fields required. MQTT/API details stay in technician setup; `GET/POST /api/connectors/mqtt-tls` stays planned/refused until real `S01`–`S06` workers exist. Show missing data and equipment association; do not diagnose pump failure or offer production telemetry until implemented and verified.

**Farid, integrator:** access Advanced from relevant block, configure supported source/recipe, inspect diagnostics, return to same builder; role restrictions apply in both modes.

## 8. Language and visual standards

| Current technical term | Default copy | Advanced terminology |
|---|---|---|
| Custom detector / detector discovery | Create a tool / What should Athena find? | Detector specification |
| HUD / System Context JSON | Your screen / Setup details | HUD / JSON |
| Asset / annotation | Example / Mark what to find | Asset / annotation |
| Dataset snapshot | Saved set of examples | Dataset version |
| Train / inference | Teach Athena / Try it | Training / inference |
| Precision / recall | Correct alerts / Known cases found | Metric definitions + denominator |
| Confidence threshold | How certain should Athena be? | Numeric threshold |
| False positive/negative | False alarm / Missed case | Full error terms |
| Release bundle | Ready-to-use version | Release bundle |

Use one-sentence microcopy, concrete example thumbnails and action labels, practical errors with recovery, status chips with text not color alone. No giant explanatory paragraphs, protocol schematics or JSON in beginner mode. Do not hide evidence, data limits, safety, or required confirmations. Keep existing `tokens.css` variables, high contrast in both light and dark themes, keyboard focus, accessible names, `prefers-reduced-motion`, and 360px mobile layout.

## 9. Execution backlog (ordered; all proposed)

| ID | Work / dependencies | Done when |
|---|---|---|
| UX-00 P0 | Freeze baseline: inspect routes/templates/scripts/tests, `RELEASE_VERSION`, `SECURE_CSP`, and `DESIGN.md`; record exact capabilities; run baseline tests and capture screenshots. | Inventory includes observed hooks, owner, restrictions and gaps; existing failures recorded separately. |
| UX-01 P0 | Shared vocabulary/navigation; scoped changes to `home.html`/`home.js`, `_sidebar.html`, existing CSS; fix `home.js` `documents` vs `fields` recipe mismatch. | Create tool visible; inspections, operations, settings and docs remain reachable with old links and pinned `data-testid`s. |
| UX-02 P0 | Outcome template picker and concise discovery; preserve `DetectorSpecificationDraft` payload/fields; send `recipe` in `project` on finalize; move wiring/JSON/AI-preview selector to Advanced; add revise-into-new-draft flow (`D03`). | Select image template, save/resume (`409`-safe), finalize once with `recipe` set, reach linked project; unsupported source clearly marked. |
| UX-03 P0 | Project stages (**Build \| Examples \| Teach \| Test \| Use**) and next-action resolver; adapt `console.html`/`console.js` `.paged` panels and `checklistSteps`/`renderOverview`; align `console.html` with shared shell conventions; keep existing API contracts unchanged. | Users see only the relevant stage; direct links, browser back/refresh and draft recovery work; no duplicate project; non-image recipes do not falsely say "No labelling tools yet". |
| UX-04 P1 | Visual predefined block editor in `checkscreen_builder.html` / `checkscreen_builder.js`; start within existing 4 stage cards (`input`, `model`, `findings`, `decision`) and strict `schema.CONFIG_KEYS`. | Select/edit supported widget settings, clear draft-vs-saved preview provenance, keyboard/touch alternatives; unsupported layouts disabled without bypassing `schema.py`. |
| UX-05 P1 | Real layout persistence + render parity in `inference/schema.py`, `inference/service.py`, `checkscreen.html`, `checkscreen.js`, and optional additive migration. | Reorder/add/remove permitted widgets (e.g. notes/count/layout); refresh restores layout; legacy `InferenceApp` records retain behavior; invalid configs and unauthorized writes rejected. |
| UX-06 P1 | Teach experience (`T01`): reviewed examples + verified negatives (`project_asset_negative`), readiness checklist + `datasets/health`, recommended compatible defaults; plan cancellation/retry. | Start eligible real job against immutable `DatasetVersion` (`snapshot: "latest"` or explicit ID); show truthful worker states, actionable failures and version. |
| UX-07 P1 | Test experience + model approval (`T02`, `T05`): show held-out metrics, sample counts, and false-alarm/missed-case examples via `results/plain` when available; explicit approval/comparison. | Real held-out metrics match server; unknown/non-vision outcomes explicitly unavailable; operator correction/feedback never silently retrains or repoints. |
| UX-08 P1 | Use/publish handoff via existing authorized `/check/<slug>` and `/api/projects/<id>/inference/apps` routes; separate model approval from screen activation/publishing. | Correct approved version runs; permission denied and unapproved/demo release (`SIM02`) blocked; existing rollback unchanged. |
| UX-09 P2 | Add operation template using existing `operations.html` guide, draw line/bays, preflight, and replay; keep capabilities and limits clear. | Existing draft/version/replay/private-scope functionality intact; users cannot confuse a test/replay or single-JPEG RTSP preview with live continuous counting. |
| UX-10 P2 | Sensor/demo and other modalities per [2026-12-10 sensor plan](2026-12-10-sensor-training-detector-implementation.md) (`S01`–`S06`, `T03`–`T06`, `SIM02`). | No fake connectivity or unimplemented training; `training/backends` recipe-awareness addressed cleanly; real sources only after integration validation. |
| UX-11 P2 | Accessibility, responsiveness (360px/390px + 1280px/1440px, light/dark), copy cleanup, dogfood and pilot. | Findings fixed; real users can complete tasks; tests cover old and new routes. |

## 10. Validation and release gates

Run baseline and targeted checks using the repo-documented environment (with `PYTHONPATH` and `VIRTUAL_ENV` unset when invoking `.venv-web/bin/python` so the project venv is isolated):

- **Repo lint, SDK/CLI tests & contract schema sync** (`.github/workflows/ci.yml`):
  - `ruff check sdk/python cli examples tests`
  - `pytest -q` (171 tests in `tests/`)
  - `python contracts/generate_json_schema.py /tmp/generated-schemas && diff -r contracts/v1 /tmp/generated-schemas/v1`
- **Console checks & targeted Django suites** (`cd web/` with `DJANGO_DEBUG=1 DJANGO_SECRET_KEY=dev-only DJANGO_SETTINGS_MODULE=athena_web.settings ATHENA_DATA_HOME=<scratch>`):
  - `../.venv-web/bin/python manage.py makemigrations --check --dry-run`
  - `../.venv-web/bin/python manage.py check`
  - `../.venv-web/bin/python manage.py test projects.tests_detector_discovery projects.tests_console projects.tests_training_ui projects.tests_checkscreen projects.tests_workflow_discoverability projects.tests_operation_setup_ui projects.tests_shared_navigation projects.tests_operator_wording projects.tests_version` (232 tests at baseline)
  - Full console suite before release/merge: `python manage.py test projects` (2,405 `test_*` methods across 83 test files) + deploy checks (`manage.py collectstatic --noinput && manage.py check --deploy --fail-level WARNING`) + `python scripts/check_licenses.py --quiet`.
- **Frontend build & browser verification:**
  - Rebuild Tailwind bundle whenever `detector_discovery.html` or `challenge_vehicles.html` classes change: `npm --prefix web run build:detector-discovery`
  - Run `bash web/scripts/run_browser_smoke.sh` (Chromium/WebKit if available) plus relevant Playwright probes (`web/scripts/checkscreen_workflow_canvas_browser.mjs`, `web/scripts/workflow_discoverability_browser.mjs`, `web/scripts/operation_a11y_browser.mjs`).
  - Verify light/dark themes, 360px/390px phone and desktop viewports, keyboard navigation, focus rings, and zero CSP violations.
- **New tests required per slice:** capability gating, autosave `409`, finalize `recipe` binding, cross-project/role isolation, legacy routes, stage resume, blocked approval for demo (`SIM02`), invalid/unsupported block rejection, and layout schema roundtrip. No untested migrations or changes to worker semantics.

Pilot targets (proposed, not measured): 5 novice users; at least 4 complete image tool creation and reach a truthful preview without help; median time to first preview ≤5 minutes excluding upload/worker time; at least 4 correctly distinguish demo from live and identify a false alarm versus missed case; zero critical safety/accessibility failures. Capture baseline first and report actual results and uncertainty, not fabricated scores. If users get stuck, simplify vocabulary/template sequence before adding more blocks.

## 11. Out of scope / decisions

No full framework migration, general-purpose visual programming engine, exact copy of external UI, auto-deployment, third-party account integration, or backend model rewrite. No secret collection through the MQTT stub. No deleting documented legacy flows. Proposed navigation, constrained layout and image-first release are product decisions recommended here, not user-validated. Revisit after pilot.
