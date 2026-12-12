# Athena OS

**Current release: 1.13.0** — the version is declared once in [`web/athena_web/settings.py`](web/athena_web/settings.py) (`RELEASE_VERSION`) and shown in the console sidebar footer, the public [`GET /api/version`](web/projects/views.py) endpoint, and the `/healthz` probe. A deployment may set `ATHENA_VERSION` only to *add* a packaging suffix (for example `1.13.0+acme`); it can never mask the released version.

Athena OS is an open-source (Apache-2.0) toolkit for industrial visual inspection and reviewed
model training. The console home starts with **photo inspections** (ask in plain language or a
ready-made check). **Custom detectors** teach models through task recipes (vision, sound, handwriting,
tables, text, signals, document fields): freeze versioned training sets, train CPU backends, and run
human-gated check screens. A third **people-counting** track covers recorded-video drafts, release
bundles, durable workers, and live RTSP installer preview. It is early: see [`ROADMAP.md`](ROADMAP.md)
for what is done and what is not. This README only claims what the source tree and its tests
demonstrate. The separate [vision-workflow tracker](docs/plans/2026-11-15-vision-workflows-task-list.md)
records locally verified slices and remaining release gates; it is not a production-readiness claim.

The public marketing site is a static React app on the [`landing`](https://github.com/DominicMathew240/Athena-OS/tree/landing) branch (no backend). It deploys to GitHub Pages and surfaces release **1.13.0**, a dense hero with window chrome (no fake nested sidebar), an **operator detection HUD** glimpse on the synthetic demo (frame check · confidence chips · not continuous live), real smoke-seed console screenshots, detector-discovery planning notes (simulated preview · not live equipment), and an **open-source interest** form so maintainers can count who wants the project. Configure `interest.endpoint` in that branch’s `frontend/src/content/site.json` (FormSubmit or Formspree) for remote delivery; until then submissions stay in the visitor browser with copy/export. This `main` branch is the product source: contracts, SDK, CLI, and the Django console in `web/`. Frontend+backend browser smoke on `main` is `bash web/scripts/run_browser_smoke.sh` (disposable DB + Playwright).

## Preview: how the system works

The live console is **Athena OS** — desktop web shell with a fixed left sidebar, light main canvas,
one blue accent from the Athena mark (see [`docs/design/DESIGN.md`](docs/design/DESIGN.md)). Screenshots
below are **1440×900 Chromium web views** of a disposable smoke seed (synthetic data), not phone
layouts and not the retired “Athena Data Labelling” dogfood chrome under `docs/dogfood/screenshots/`.

Three workspaces share that shell:

1. **Inspect (home)** — ask in plain language, start a ready-made photo check, or open past inspections.
2. **Build → Custom detectors** — recipe projects: add data, label, freeze a training set, teach on CPU,
   approve a candidate, then run a human-gated check screen. Nothing is approved or published automatically.
3. **Build → People counting** — private recorded-video / RTSP-preview operations drafts (in progress).

![Home desktop: left sidebar Athena OS, ask in your own words, ready-made inspections.](docs/readme-screenshots/01-home-desktop.png)
*Home (desktop web). Sidebar: Inspect / Build / Settings / Learn. “What do you want to check today?”*

![Custom detectors desktop: project list and completed Overview for a smoke project.](docs/readme-screenshots/02-detectors-desktop.png)
*Build → Custom detectors (desktop web). Projects table, role banner, Overview counts when a project is open.*

![Teach the computer desktop: readiness warnings; finished run files a candidate only.](docs/readme-screenshots/03-teach-desktop.png)
*Teach the computer (desktop web). A finished run only ever files a **candidate**; a person must approve before use.*

![Check-screen builder desktop: four-step setup and live preview.](docs/readme-screenshots/04-check-builder-desktop.png)
*Check-screen builder (desktop web). Configure input, approved model, findings, and human decision; preview matches the saved screen.*

![New inspection desktop: drop photos and optional mark-areas on the picture.](docs/readme-screenshots/05-inspect-new-desktop.png)
*New inspection (desktop web). Still-frame photo checks; not live monitoring.*

![Operator check screen desktop: detection HUD with boxes and confidence; model opinion needs a person.](docs/readme-screenshots/06-check-operator-desktop.png)
*Operator check screen (desktop web). Detection HUD on this picture — not continuous live video. “Not a final determination — a person decides.”*

**Custom-detector loop (Build → Custom detectors).** Create a project → add data (pictures, WAV, CSV/XLSX, …) →
label (boxes, clip labels, transcripts, field maps; SAM+CLIP suggestions stay **Needs review**) → freeze a
hashed training set → teach on a CPU worker (the web process never loads torch) → approve → check & improve.
Check-screen corrections can be pulled back as Needs-review data for the next round.

**Custom-detector discovery (1.13.0).** A guided, resumable planning draft can capture a proposed task,
evidence, source, workflow, and project setup; user confirmation creates an immutable specification
revision and hands the plan to a custom-detector project. This is planning only: it does not connect
equipment or data sources, ingest data, train or run models, or publish a working screen or HUD. The
discovery wizard includes an isometric plant-room scene, a modality-driven HUD preview, a deterministic
context-JSON contract, and a Claude-model label toggle (simulated layout only — no model is called).

### Detector discovery in action

The wizard currently has five stages — role/goal, asset/failure, environment/sensors, data in/out, and
project setup — then previews a modality-aware HUD and a deterministic system-context JSON contract.
Several stages ask for multiple details; simplifying this flow is a priority described below.

![Step 1 — Role & goal: who you are and what decision the detector should help with.](docs/readme-screenshots/07-discovery-step1-role-goal.png)
*Step 1 — Role & goal. The prompt is reduced to plain language: role, industry, decision, KPI, and who acts on alerts.*

![Step 2 — Asset & failure: pick plant-room systems and describe the symptoms to watch for.](docs/readme-screenshots/08-discovery-step2-asset-failure.png)
*Step 2 — Asset & failure. Chip selectors for lifts, switchgear, chillers and pumps, plus free-text evidence and exclusions.*

![Step 3 — Environment & sensors: capture route, location, sensor type, and data source.](docs/readme-screenshots/09-discovery-step3-environment-sensors.png)
*Step 3 — Environment & sensors. Data type, source, units/sample rate, and constraints in a single short form.*

![Step 4 — Data in / out: inbound protocols, outbound actions, and what the HUD should show.](docs/readme-screenshots/10-discovery-step4-data-in-out.png)
*Step 4 — Data in / out. Suggested protocols from selected sensors, plus the alert action and owner.*

![Step 5 — Generate HUD: review summary, project setup, and the live preview scene.](docs/readme-screenshots/11-discovery-step5-generate-hud.png)
*Step 5 — Generate HUD. The review summary, project name auto-filled from the role/goal, and the
isometric plant-room scene with simulated readings and the modality-driven HUD preview.*

![HUD preview close-up: asset health, trend widgets, and the simulated status badge.](docs/readme-screenshots/12-discovery-hud-preview-closeup.png)
*HUD preview close-up. Widgets change automatically based on the selected data modality — numerical,
visual, mixed, or unknown.*

![Control-room dark theme applied to the discovery page.](docs/readme-screenshots/13-discovery-dark-mode.png)
*The same discovery page in control-room dark mode.*

**Video demo.** A 20-second walkthrough of the detector-discovery workflow, including the O&M example,
step navigation, simulated scene, and dark-mode toggle:

<video src="docs/readme-screenshots/detector-discovery-demo.mp4" controls width="100%"></video>

**Challenge 02 — Safer Urban Mobility (1.13.0).** A standalone challenge page at `/challenges/vehicles`
demonstrates how detector discovery maps to a real-world problem: detecting unsafe vehicle behaviour or
traffic incidents using 5G edge and synthetic data. It walks through a three-step workflow (detect issue,
verify evidence, guard false alarms) with a simulated live demo and scenario loader. This is a prototype
demonstration; it does not connect to live traffic systems or dispatch real alerts.

| Capability | What exists | Not included |
|---|---|---|
| Custom-detector discovery | Save/resume a planning draft; confirm an immutable specification revision; hand off to a project; simplified five-step prompt with auto-filled project name; modality-driven HUD preview with shared config; isometric scene; deterministic JSON contract | Equipment/data connections, ingestion, training/inference, and live or published HUD |
| Challenge 02 (Safer Urban Mobility) | Three-step detect → verify → guard workflow; simulated live demo; scenario loader; Tailwind-styled HUD sharing detector-discovery tokens | Live traffic-system connections, real 5G edge ingestion, dispatch of real alerts |

### Next development priorities

The following is a **proposed backlog, not a description of released functionality**. Design the
detector journey first for non-technical users, and prioritize IoT sensors and device APIs for live data.
The specific device/API and the order for redesigning pages across the app still need confirmation.
Preserve the current HUD's visual direction while making setup and operational data easier to understand.

#### 1. Make custom detector setup easier

- [ ] Replace the dense discovery journey with a guided **basic setup**: what to monitor, what to
  detect, and where data comes from. Show one decision at a time, using visual choices and editable
  examples for common use cases. Let users save a draft and choose “I don't know yet.”
- [ ] Move protocols, sample rates, exclusions, alert destinations, and other technical details into
  optional **Advanced settings**. Preserve existing draft data and validation; ask for missing details
  only when they are needed for a particular connection or action.
- [ ] Show an editable visual summary of **data → detector → HUD**, with a clear next step. Keep
  project creation, model training, source connection, and publishing as distinct actions.
- [ ] Test the journey with non-technical users and record completion, time, points of confusion, and
  abandoned steps before deciding whether it is simpler.

#### 2. Offer live and simulated HUD data

| Proposed mode | User experience | Delivery requirement |
|---|---|---|
| **Live data** | Choose a supported source, test the connection, map fields to HUD widgets, and see actual readings and source timestamps. | Implement and validate a specific connector and runtime first; show connection health, last update, units and stale/offline/error states. |
| **Simulated data** | Explore the same HUD without a source using clearly labelled example scenarios. | Provide repeatable, modality-appropriate fixtures with a persistent **Simulated** label; keep simulated records separate from real observations, alerts, exports and training data. |

- [ ] Add an explicit mode choice and make it visible on the HUD and individual widgets. The default
  and switching behavior are open product decisions; never silently replace a failed live feed with
  simulated values. On disconnect, label the last reading as stale and offer reconnect.
- [ ] Connect one real IoT sensor or device API as a pilot source end to end, using existing connector and permission patterns where
  applicable. Confirm source ownership, access, field mapping, refresh cadence, time zone, and retention;
  do not treat the protocol names in discovery as implemented integrations.
- [ ] Add realistic demo scenarios for normal, warning, missing data, and recovery; distinguish a
  simulated reading from an actual model inference. Do not send real notifications or trigger external
  actions from demo mode.
- [ ] Verify source isolation, timestamps, disconnect/reconnect, delayed and malformed events, mode
  switching, and access control with automated tests, followed by a controlled real-source pilot.

#### 3. Make important pages visual and easier to scan

- [ ] Review the detector, dashboard, training and dataset pages with users; prioritize pages by
  frequency of use and observed confusion. Replace repeated paragraphs with concise labels, contextual
  help and one clear primary action per screen.
- [ ] Use responsive bento-style cards for useful summaries such as project progress, data readiness,
  training status and recent activity. Add meaningful diagrams, icons or small charts where they explain
  a decision; retain tables where users need to compare, sort or inspect detailed records.
- [ ] Include meaningful empty, loading, error and no-permission states. Verify keyboard navigation,
  text alternatives, contrast and mobile layouts; graphics must not be the only way to understand status.

#### 4. Improve the complete detector workflow

- [ ] Make data readiness visible: imported examples, labels needing review, class balance and the next
  action before training. Identify missing or unsupported inputs without implying model quality.
- [ ] Present evaluation in plain language, including false positives and missed detections on a
  representative reviewed dataset; link results to examples and retain model/data provenance.
- [ ] Keep human review, explicit model approval and rollback in the loop. Validate real-world accuracy,
  performance and resource use for a chosen pilot before making operational claims.

The existing [cross-industry detector plan](docs/plans/2026-12-06-cross-industry-custom-detector-workflow.md)
contains the technical dependencies, integration safeguards and pilot gates behind this backlog. Sequence
the UX simplification and labelled demo first; develop a live integration after a source and pilot owner
are selected. The priorities can change after the first user interviews.

**What a first run looks like.** Install, complete first-run setup (first account is administrator), open
home, connect an AI model if you want instant photo inspections, or open **Custom detectors** for the
teach loop. Preview images: local prototype, synthetic smoke data, current shell, desktop viewport.

### Teaching recipes (`GET /api/recipes`)

Every recipe runs the same guided project → snapshot → teach → candidate → approve lifecycle where a
training backend exists; only what you upload and how you label it changes. Screenshots above are
from the vision recipe. All recipes below are **available** in the registry today and verified on
**synthetic data only** unless noted.

| Recipe key | What you upload | How you label | Backend / outcome |
|---|---|---|---|
| `vision-detection` (default) | JPEG/PNG/WebP | Boxes (+ optional SAM+CLIP suggestions) | `torchvision-fasterrcnn` (CPU); COCO/YOLO export |
| `audio-classification` | WAV clips | One label per clip | `audio-wav-cnn` (ONNX-or-torch artifact) |
| `handwriting-ocr` | Handwriting pictures | Typed transcript per picture | `ocr-trocr` (Microsoft TrOCR fine-tune; admin-gated download; base-weight licence not verified — see `web/DEPLOYMENT.md`) |
| `tabular-prediction` | One CSV/XLSX | Choose the target column | `tabular-sklearn` ensemble |
| `text-classification` | CSV of `{text, label}` | Label column categories | `text-sklearn` (bag-of-words / TF-IDF + linear) |
| `signal-classification` | Wide-format signal CSV | Label column categories | `signal-sklearn` (window stats + linear); forecasting/anomaly out of scope |
| `document-fields` | CSV/XLSX of structured records | Fields as `name:type` (text/number/date) | Rule-based validation + version-to-version table eval — **no trained model** |

Honest limits shared by the non-vision recipes: model quality is unmeasured on real industrial data;
no real-operator usability session has been run; check screens serve **image** models today
(including OCR text answers) — audio, table, text, and signal models cannot sit behind a check
screen yet.

### Operations (people counting, private, in progress)

A second workflow covers recorded-video and live-camera operations: private sites and sources, an
operation draft with a counting line and human reference marks, named polygon bays, and an
immutable, versioned component chain — source view, geometry, recipe, policy, screen, and an
approved-model binding — that can be assembled into an append-only **release bundle** (a release
candidate; full publication/runtime of live counting is not complete).

**What is in 1.7.0–1.12.1 (tree + tests):**

| Slice | What it does | Honest limit |
|---|---|---|
| **Recorded video sources** | Whole-file H.264 MP4 imports with decode validation, private byte storage, checksums, recording clock + ingestion time (`POST /api/operation-sources/<id>/recordings`) | Site-local private storage only |
| **Drafts & geometry** | Guided resumable stepper; counting line; keyboard-accessible geometry; named four-corner bays (T17); localStorage autosave (T15) | Draft cannot publish a live count by itself |
| **T18 + T24–T31 (1.7.0)** | Recorded runtime path, aggregates, parking surfaces, docs/wiki for the operations track | Continuous live counting not enabled |
| **T32 (1.8.0)** | Replay / parking miss diagnosis with a console surface | Diagnostic aid — not a full SOC |
| **T33 (1.10.0 / 1.10.1)** | Event-linked learning examples and verified negatives from diagnosis; content-hash dedupe; owner-scoped capture/list/status APIs | Frame bytes and boxes are added by T37 |
| **T34** | Owner/role-scoped review queues with bounded sampling and reviewer status controls | Review truth remains separate from candidate suggestions |
| **T35** | Deterministic recording/session-aware splits, leakage checks, train-only post-split augmentation | Representative data quality remains open |
| **T36** | Guided teaching from an operation draft with frozen model/data/config lineage, progress, cancel and retry | Uses the verified detector path added by T37 |
| **T37 (1.11.0)** | Source-bound frame review and checksummed dataset materialization; CPU Faster R-CNN fine-tuning, candidate artifact registration, held-out evaluation, cancellation and failure handling | Synthetic fixtures only; representative authorized footage and per-condition quality review remain open |
| **T19 durable workers** | `OperationExecution` jobs; `manage.py operation_worker` / `operation_supervisor`; DB lease, multi-worker safe, crash reclaim, finish-once | Execution step is still a **verified-replay placeholder** (byte-verify recording + replay human reference events) |
| **T23 event ledger** | Append-only `OperationEvent` ledger; idempotent commit; aggregates from raw events | Wired through the worker step for reference events |
| **T10 live RTSP (1.9.0 / 1.9.1)** | Allow-listed `rtsp://` / `rtsps://` probe via ffprobe (TCP, H.264); single JPEG installer preview; credentials via T11 vault (no userinfo in URL); role table includes live-rtsp routes | **No continuous live execution, tracking, or counting from RTSP** |
| **CI fixes (1.12.1)** | Preserve presentation frames when packet durations overlap and ignore stale training-frame review responses | No new real-footage quality claim |
| **Digital twin preview (1.12.0)** | Rotatable illustrative scene and browser-local self-contained GLB/glTF viewer | No connected telemetry or equipment mapping; models are not persisted |
| **Preflight** | `GET /api/operation-preflight` — video checking, private storage, teaching/check helpers, picture-reading model | Reports gaps; does not invent missing pieces |

Live RTSP config and API: [`docs/guides/live-rtsp.md`](docs/guides/live-rtsp.md). Set
`ATHENA_APPROVED_RTSP_HOSTS` (exact hosts). Empty allow-list refuses every preview.

### Try it locally

```bash
python -m pip install -r web/requirements.txt numpy
export DJANGO_DEBUG=1
export ATHENA_DATA_HOME="${ATHENA_DATA_HOME:-$HOME/.athena-os}"
python web/manage.py migrate
python web/manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000> and complete first-run setup (the first account becomes administrator; or run `python web/manage.py createsuperuser`). Without `DJANGO_DEBUG=1`, the console runs in production mode and requires `DJANGO_SECRET_KEY` and `ATHENA_ALLOWED_HOSTS`. To run background jobs locally, start the required worker(s) in separate terminals (`python web/manage.py train_worker`, `python web/manage.py inference_worker`, and optionally `python web/manage.py autolabel_worker` after `pip install -r web/requirements-autolabel.txt`). Full self-hosting guide (TLS, workers, Docker, S3, live RTSP): [`web/DEPLOYMENT.md`](web/DEPLOYMENT.md). To try the SDK and synthetic pipelines instead: [`docs/getting-started.md`](docs/getting-started.md).

### What each part is for

| Piece | What it does |
|---|---|
| **Console** (`web/`) | The product shell: Home (inspections), Custom detectors (seven recipes), People counting, AI model settings, Access, Docs. Sign-in; four roles (Viewer, Labeler, Trainer, Approver) enforced server-side on every write. Design: [`docs/design/DESIGN.md`](docs/design/DESIGN.md). |
| **Durable workers** (`web/`) | Training, inference, auto-label and operation-execution workers that run outside the web process, claim jobs atomically, and recover from crashes. See [`web/DEPLOYMENT.md`](web/DEPLOYMENT.md). |
| **Contracts and SDK** (`sdk/python`, `contracts/`) | Versioned Pydantic contracts for observations, assets, models, findings, evidence, policies and actions; generated JSON Schema checked in. Needs Pydantic 2.11+. |
| **CLI and examples** (`cli/`, `examples/`) | Contract validation and synthetic image/audio pipelines. The YOLO example adapter needs `ultralytics` (**AGPL-3.0**) — read the warning in [`docs/getting-started.md`](docs/getting-started.md) first. |
| **Reference connectors** | Folder-drop and HTTP-push connectors with retries, backpressure and an idempotency ledger: [`docs/guides/writing-a-connector.md`](docs/guides/writing-a-connector.md). |

## Versioning

The console follows **semantic versioning** starting at `1.0.0`. The version lives in exactly one
place (`RELEASE_VERSION` in [`web/athena_web/settings.py`](web/athena_web/settings.py)) and is read
through [`athena_web/version.py`](web/athena_web/version.py):

- `GET /api/version` → `{"name": "athena-console", "version": "1.13.0"}` (public; a bug report
  should not need an account)
- `GET /healthz` → the version alongside the database/media readiness checks
- the console sidebar footer → `Athena OS 1.13.0` on every page

Recent console tags on `main` (feature commits):

| Version | Headline |
|---|---|
| **1.13.0** | Guided custom-detector planning, resumable drafts, confirmed-specification project handoff; modality-driven HUD preview and isometric scene; Challenge 02 Safer Urban Mobility demonstration page |
| **1.12.1** | Preserve recorded presentation frames and prevent stale training-frame review responses |
| **1.12.0** | Local digital twin model preview; theme-aware training-frame fixes and browser coverage |
| **1.11.3** | Fix primary-button and selected-example text contrast on the public landing page |
| **1.11.2** | Fix FFmpeg VFR fixtures and include the ONNX exporter dependency for audio training |
| **1.11.1** | CI: provision ffmpeg and the pinned CPU detector worker stack for the console integration suite |
| **1.11.0** | T37 source-bound reviewer frames, session-split dataset materialization and CPU Faster R-CNN candidate training |
| **1.10.3** | README Preview: 1440 desktop web captures (sidebar shell), not phone/evidence crops |
| **1.10.2** | README preview uses current Athena OS shell (not old Data Labelling dogfood shots) |
| **1.10.1** | CI: T33 role table, migration index names, label gate on learning-example writes |
| **1.10.0** | T33 event-linked learning examples and verified negatives; docs honesty for seven recipes |
| **1.9.1** | T10 live-rtsp routes declared in the role/access table |
| **1.9.0** | T10 live RTSP connect + installer JPEG preview |
| **1.8.0** | T32 replay/parking miss diagnosis console surface |
| **1.7.0** | T18 + T24–T31 recorded runtime, aggregates, parking, operations docs |

The SDK and CLI packages (`athena-sdk`, `athena-cli`) are versioned independently at `0.1.0` in
their own `pyproject.toml` files; they will track the console's major version when their public
contracts stabilise.

## What exists today

- **Athena console** (`web/`, Django): **Athena OS** shell (light theme + optional control-room dark mode), home for photo
  inspections, custom-detector discovery planning (with modality-driven HUD preview and isometric plant-room scene) and
  projects across seven recipes, labelling with optional SAM +
  CLIP suggestions that stay
  **Needs review** until accepted, people-counting drafts, a Safer Urban Mobility challenge demonstration page, AI model
  settings, access roles. Self-hosting:
  [`web/DEPLOYMENT.md`](web/DEPLOYMENT.md); developer notes: [`web/README.md`](web/README.md); design contract:
  [`docs/design/DESIGN.md`](docs/design/DESIGN.md).
- **Dataset versioning and export (JSON API plus a "Make a training set" console panel)**: immutable numbered versions of the
  accepted labels/boxes, deterministic train/val/test splits, a hashed manifest, and COCO or YOLO zip export for
  image detection (generic `manifest` export for non-box recipes).
  See [`docs/guides/data-export.md`](docs/guides/data-export.md).
- **Extension contracts (plugin-author guides)**: the modality-plugin, task-recipe and training-backend
  interfaces every data kind runs through — including honest limits (no payload versioning policy yet, no community
  plugin yet). Start at [`docs/guides/extension-overview.md`](docs/guides/extension-overview.md).
- **Teaching, models and check screens (prototype)**: one-button "Teach the computer", CPU backends per recipe,
  model stages with an approval note, check screens for image models, four access roles, and a reviewed path from
  operator corrections back into Needs-review data ([`docs/guides/improve-loop.md`](docs/guides/improve-loop.md)).
  Synthetic-verified; no real-operator usability session. See [`docs/guides/model-quality.md`](docs/guides/model-quality.md).
- **Seven teaching recipes (synthetic-verified)**: vision, audio, handwriting OCR, tabular, text, signal, and
  document-fields — all registered `available: true` via `projects.tasks` / `GET /api/recipes`.
- **Operations track through 1.12.1**: private sites/sources, recorded-video drafts, release-bundle chain,
  durable workers (T19), event ledger (T23), parking/replay diagnosis (T32), event-linked learning examples and
  verified negatives (T33), review queues (T34), session-aware splits (T35), guided teaching (T36),
  source-bound frame review and synthetic-fixture detector training (T37), live RTSP installer preview (T10), and a
  disconnected illustrative digital twin with a local GLB/glTF viewer.
  Design notes under [`docs/plans/`](docs/plans/)
  and [`docs/guides/live-rtsp.md`](docs/guides/live-rtsp.md). T33 APIs:
  `POST /api/operation-executions/<id>/learning-examples/capture`,
  `GET/POST /api/operations/<id>/learning-examples`,
  `POST /api/operation-learning-examples/<id>/status`.

## What does not exist yet

Detector discovery does not connect equipment or data sources, train or run models, or publish a working HUD; its
saved specification and project handoff are planning artifacts. Dataset-rights/evidence approval, a real-operator
trace of the correction-to-new-model path, connectors for any real scanner (only reference connectors exist),
digital-twin telemetry or equipment mapping, representative-footage accuracy for any recipe, continuous
live RTSP counting/tracking/event production, check-screen serving for non-image models, and a full runtime that
publishes and runs operation release bundles beyond verified replay of recorded reference events. Do not treat the
console as a complete production operations stack or a finished dataset manager.

## Licences

Code is Apache-2.0 ([`LICENSE`](LICENSE)); docs are CC-BY-4.0 ([`docs/LICENSE`](docs/LICENSE)). Third-party
notices: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Model weights that the auto-labeller and training
workers download at runtime have their own terms — including an unresolved deployed-use caveat on CLIP and
unverified/uncleared base-weight licensing on TrOCR: see [`docs/LICENSE_AUDIT.md`](docs/LICENSE_AUDIT.md)
(*"This is an engineering audit, not legal advice"*), the "Licences and model terms" section of
[`web/DEPLOYMENT.md`](web/DEPLOYMENT.md), and [`docs/guides/legal-review-checklist.md`](docs/guides/legal-review-checklist.md)
before making any public or commercial claims.

## Where to start

[`docs/getting-started.md`](docs/getting-started.md), [`docs/architecture-overview.md`](docs/architecture-overview.md),
[`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md).
