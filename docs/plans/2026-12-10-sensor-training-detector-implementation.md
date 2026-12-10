# Athena OS: sensor integration, custom detector and training experience

Date: 10 December 2026  
Status: Proposed implementation and task list. This document does not claim that the proposed features are already built or validated with users or equipment.  
Scope: the custom detector and training experience, with MQTT and HTTP API sensor connectivity as the first integration targets.  
Related: [cross-industry detector plan](2026-12-06-cross-industry-custom-detector-workflow.md), [signal classification plan](2026-11-20-os-sig-001-signal-classification.md), and [training backend guide](../guides/writing-a-training-backend.md).

## 1. Product goal

Let a person without AI or software engineering experience describe what they want to monitor, connect compatible data, prepare examples, train an appropriate model and understand its results. Provide a guided route, clear next actions, and an advanced option for a technician. The same project should connect the setup, data, training and results rather than make the user rebuild the context at each page.

First deliver a supported, observable path for **MQTT over TLS** and **HTTPS JSON**. An HTTP push webhook and polling a third-party API are distinct integration modes and require different configuration. Device compatibility depends on its actual payload, authentication, network and sampling characteristics; supporting a protocol does not mean every device works automatically. A sensor can also provide context alongside an image detector, but combining sensor and vision features in one model is a later, separately validated capability.

**Confirmed requirement:** when no data sources are connected, show simulated data so users can explore the experience. Label it clearly and keep it separate from real measurements, operational outcomes and production training data.

## 2. Current foundation and gaps

Code and documentation inspection on 10 December 2026; no live deployment, hardware or usability test was performed.

| Area | Observed in repository | Remaining work |
|---|---|---|
| Detector discovery | `web/projects/detector_discovery_views.py` offers owner-scoped drafts, revision conflict checks, finalization, immutable revision records and optional `ProjectCreateForm` project creation. `detector_discovery.html` and JS offer sensor and protocol choices. | The workflow is explicitly planning-only. Selecting MQTT, an API, or a screen suggestion does not connect equipment or implement an action. The current draft is read-only after finalization; make a clear revision path. |
| Guidance | `detector-discovery.js` contains an illustrative facility scene, protocol/config snippets and predictive language. | Clearly label the scene and examples as simulated; remove or qualify example statements that could imply active prediction, sensor buffering, fusion, or measured temperature. |
| Project data and teaching | `training_views.py` offers readiness, runs, cancellation, model evaluation, approval and rollback; dataset endpoints are in `urls.py`. One-click training can freeze the latest snapshot and queue a run. | Provide one coherent, plain-language path with accurate readiness, permissions, unsupported-recipe states, results and return navigation. Reuse server decisions rather than duplicating validation in the browser. |
| Signal learning | `training/signal_sklearn.py` implements classification of a specific labeled wide-format CSV with window statistics and logistic regression. | It is not a live telemetry ingestor, general anomaly detector, forecasting system or multimodal fusion model. Sensor records need a deliberate reviewed export and compatible labeled windows. Existing random row split may leak correlated windows; grouped/time-based evaluation is required before claiming operational results. |
| Backend selection | `/api/projects/<id>/training/backends` currently targets image projects. Readiness handles available recipes across modalities. | Build a recipe-aware capability response or extend the endpoint compatibly; do not assume its image backend list covers signal projects. |
| Source security and runtime | Existing camera preview, permissions and credential patterns may be reusable; exact fit must be audited. | No MQTT or HTTPS telemetry runtime was established by this review. Implement and verify an isolated worker, credentials, network controls, data quality and tenancy. |

Do not overwrite or reinterpret the current project modality/task, approved model, or release when the discovery specification changes. Mark downstream components as needing review.

## 3. Who the experience is for

These are **hypothetical personas**, not validated customer research.

| Persona | Goal and context | Needs from the product |
|---|---|---|
| Aina, farm owner | Monitor an irrigation pump and understand unusual readings. Uses a phone and may have intermittent connectivity; a supplier set up her sensor. | Simple language, save/resume, “ask my technician” instructions, last reading and timestamp, and human review. |
| Ravi, building facilities supervisor | Prioritize electrical and pump inspections across equipment; has historical inspections and an IoT provider. | A combined project view, observable equipment, clear data quality, review queue and reports without overstating diagnoses. |
| Mei, operations analyst | Builds a visual detector for product defects using reviewed images. Comfortable with spreadsheets but not model configuration. | Example labels, dataset quality checks, training progress, false alarms and missed examples, and model comparison. |
| Farid, technician or integrator | Configures the broker or API and knows networking but is not the business owner. | Limited access, explicit broker/topic or HTTPS settings, connection tests, payload mapping, diagnostics and a safe way to hand the project back. |

Use Aina as the main walkthrough and Mei to validate the image training journey. Test later with real users rather than presenting their stories as observed behavior.

## 4. Walkthrough A: a farm owner connects a pump sensor

1. **Create.** Aina chooses “Create a detector” → “Monitor equipment” and names it “Irrigation pump.” She writes “Help me notice unusual pump behavior.” Suggestions are editable; no failure or threshold is inferred.
2. **Select a source.** She selects “Sensor readings” → “Connect a sensor.” Choices: “MQTT,” “An API that sends readings,” “An API I read from,” and “I don't know.” Each includes a one-sentence explanation and an “Ask my technician” option. An unsupported device remains planned, never shown as connected.
3. **Get help.** She saves the draft. Farid, given appropriate project access, provides broker/endpoint settings and credentials in a separate secure configuration flow. He chooses a real sensor and sample payload; no secrets appear in the discovery document, invitation text or logs. Before a sharing feature exists, the interface must not pretend an invitation was sent.
4. **Explore while waiting.** With no connected source, Aina automatically sees a clearly marked simulated pump example, including normal, unusual and missing-reading scenarios. She can pause it or choose Connect a sensor; no real device or actual pump condition is implied.
5. **Test and map.** The connector reports connectivity and receives an actual message. Farid maps the numeric value, timestamp, device ID and unit; the screen displays a redacted sample, time, units and any errors. A successful network connection alone is not proof that a usable reading has arrived. Example readings are labelled as examples.
6. **Check data.** Aina sees “Receiving,” “Waiting for the first reading,” “Disconnected,” or “Reading is old,” plus last observed and received times. She confirms the unit and equipment association with Farid. A missing reading is not displayed as zero or diagnosed as pump failure.
7. **Choose what to teach.** If she has reviewed, labeled examples that fit an available signal recipe, the product guides her to prepare and review them. Otherwise it explains that connection alone cannot train a model and suggests collecting and labeling data or using a manually configured threshold only if that feature has actually been implemented.
8. **Train and check.** She sees readiness and practical blockers, starts an eligible run, and reviews results on independent examples. A human checks false alerts and missed cases before approving the model. No automatic equipment control occurs.
9. **Return later.** The project shows the source health, current data preparation status, model stage and next action. Any stale sensor or failed job gets a clear recovery step.

## 5. Walkthrough B: a visual quality detector

1. Mei creates a detector for “damaged packaging,” describes examples and exclusions, and confirms the output classes. The wizard creates a project with compatible confirmed modality and labels; it must not invent labels from failure modes.
2. She adds representative images including normal and damaged cases, labels and reviews them, then sees data coverage and readiness. If the current dataset implementation cannot include a verified empty image as a negative, the UI says so and the feature is tracked below; it must not call an unlabeled image a confirmed negative.
3. On **Teach your model**, a plain-language checklist explains which reviewed examples are missing. Advanced settings stay collapsed. The run uses an immutable dataset version and the available worker, with clear queued, running, failed, cancelled and finished states.
4. The results page shows held-out evaluation, sample size, per-class precision/recall where available, examples of false alarms and missed defects, and coverage limitations. If an item cannot be produced by the current evaluation, show “not available” and why.
5. Mei compares models only on a valid comparable test set and reviews the model before approval. Approval does not automatically publish an operation or control equipment.

## 6. Page and interaction requirements

### Custom detector

- Keep a short stepper: **Goal → Equipment and data → Review → Create**. Integrate the existing steps rather than silently removing stored fields. Start with task language; keep technical source and network fields behind a technician path.
- Offer Save and exit, editable examples, “I don't know,” keyboard support, mobile layouts and clear inline errors. Preserve draft on network failure and handle revision conflict with reload/compare instead of silent overwrite.
- Review card: goal, equipment, data sources, labels, proposed outputs and current capability: **Available**, **Needs setup**, **Planned**, **Not supported**, or **Unknown**. Compute capability status on the server from installed/enabled capabilities and access; historical snapshots record the catalog version. Don't trust a client-supplied availability claim.
- After create: open the created project and show the next action appropriate to its actual recipe and state. For finalized drafts, add a new editable revision flow with a source revision and explicit change-impact review.
- Mark all generated illustrations and sample predictions as examples. Never display simulated readings, delta-T or predicted time to failure as measured facts.

### Training page

- One page organized as **1. Prepare examples → 2. Check readiness → 3. Teach → 4. Review results → 5. Approve**. Anchor each stage to the same project and dataset/model version; support deep links and resume.
- Translate actual readiness blockers into specific actions: e.g. “Review 12 images,” “The training worker is offline,” or “Teaching is not available for this data type.” Derive counts from APIs, not mocked UI. Distinguish blockers from warnings and do not expose a start button when server readiness forbids it.
- Show model and dataset versions, training status, last update, cancellation, safe recovery, required pretrained-model terms, and clear failures. Allow detail to expand for technical users; don't claim a percentage if the worker doesn't report one.
- Show held-out data and metric definitions in plain words: precision describes how many alerts were correct; recall describes how many known cases were found. Surface false-positive and false-negative examples when ground truth and evaluation artifacts permit; link to correction/review without silently retraining or changing an approved model.
- Clearly display validation limits and a warning if comparisons lack an independent compatible test set. Provide an explicit approval step and maintain rollback behavior already supported by the lifecycle.

### Simulated data when no source is connected

- Automatically show **Simulation · No data source connected** in the detector project and relevant preview panels when the project has no connected source. Explain that values and events are examples and provide a prominent **Connect a source** action. This includes a new project with zero sources and one with sources configured but none connected; show the real connection status alongside the simulation banner.
- Use deterministic, seeded sample scenarios relevant to the selected equipment: normal readings, an illustrative unusual pattern, and missing data. Label all graphs, readings, timestamps, events, example predictions, and exports as simulated; make units and timestamps plausible but never imply a real measurement. No simulated estimate is a diagnosis.
- When a real source becomes connected, move to its real source view only after a valid reading arrives; explicitly indicate the switch. When a configured source disconnects or becomes stale, preserve and display its real health and last real reading. If no source is connected, simulation may be displayed in a separate labelled example panel; it must never be silently substituted into the live graph or hide the outage. A connected but stale source remains stale, not automatically healthy.
- Users may explore a guided training demonstration using a separate, clearly marked synthetic sample dataset and an example or actual demo run, labelled accurately. A simulated or synthetic-only model/result is a demonstration: block approval or deployment for real operations. Never mix synthetic and real samples in a production dataset without an explicit user-selected, auditable workflow and separately validated policy. Demonstration metrics do not establish real-world model quality.
- Provide a reset for demo data; no real alert, webhook, equipment action, or production data mutation originates from the simulator. Simulated items remain visibly marked in exports and reports; where provenance cannot be preserved, disable export.

## 7. Proposed technical design

### 7.1 Components and boundaries

`Discovery wizard → confirmed project/specification → source configuration → connector worker → validated readings → reviewed dataset export → existing training worker → evaluated ModelVersion → human approval`.

- Extend the existing Django project and permission model, not an unrelated sensor product. Keep discovery revisions free of credentials and live measurements. Connectors have their own lifecycle and capability checks.
- Run broker clients and outbound HTTP polling in supervised workers, never inside browser requests or the Django request process. A broker subscription consumes messages from a user-provided broker; the platform need not host a broker. HTTPS push is received via a dedicated authenticated endpoint, not a browser session.
- Initial deployment topology must support an approved site gateway or allowlisted route to private OT networks; do not let arbitrary internet-facing requests reach private addresses. Define network policy for each deployment; public hosted and customer-hosted modes have different trust boundaries.
- Suggested records: `SensorSource` (project, type, owner, status, version), `SensorConnectionConfig` (encrypted secret reference, broker or endpoint settings, mapping and allowed target), `SensorReading` (source, observed_at, received_at, value, unit, quality, source event ID), and `SensorConnectionEvent` (redacted diagnostics). Exact names and placement should follow existing model conventions. Add indexes on source/time and an explicit data retention policy. Avoid using image `Asset` as a physical device.
- Tenant/project checks apply on every lookup and worker job. Project creation and source binding must be transactional where needed. Secret values live in the configured secret store or established encrypted credentials mechanism, with rotation and deletion; UI displays only presence and last update.

### 7.2 MVP protocol contract

| Mode | Configuration | First usable milestone | Important limits |
|---|---|---|---|
| MQTT | Broker hostname/port, MQTT 3.1.1 or 5.0 capability confirmed by selected client, TLS verification, username/password or supported certificate, explicit topic filter, QoS 0/1, client ID and JSON mapping. | Receive, validate and display a real reading from one authorized broker and topic. | QoS 1 can redeliver; retained messages can be old; broker access and topic authorization are external prerequisites. No universal deduplication without source IDs. |
| HTTPS push | Dedicated source-scoped HTTPS URL, provisioned rotating credential or signed request, JSON mapping, body size and rate limits. | Authenticated device/gateway POST produces a visible validated reading. | Never treat knowledge of the endpoint URL as authentication; protect against replay with timestamp plus unique event ID where the sender supports it. |
| HTTPS poll | Allowlisted HTTPS base URL and endpoint, method GET, documented auth, bounded interval/timeouts and JSON mapping. | Test and periodically fetch a real sensor reading from one supported API. | Separate worker, DNS/IP/redirect checks at connect time, no arbitrary browser-supplied endpoint access to internal services. Rate limits and vendor APIs vary. |

Scope each adapter to bounded JSON numeric readings first. Record other payload types as unsupported until explicitly implemented. Test the push and polling modes independently. A successful handshake is not the same as a valid message.

Example producer payload (illustrative, no credentials):

```json
{"device_id":"pump-01","event_id":"pump-01-1842","observed_at":"2026-12-10T08:15:00Z","temperature_c":38.5}
```

Map `temperature_c` → value and `°C` → unit. Require finite values and a consistent unit per mapping; parse timestamps as timezone-aware UTC and retain `received_at`. If `observed_at` is missing, mark event time unknown rather than silently implying device measurement time. Quarantine malformed, out-of-range per configured validation rules, or incompatible-unit data with a redacted explanation. Deduplicate with a source-scoped stable event ID when supplied; without one, do not promise exactly-once delivery. Configurable staleness is based on expected cadence and timestamp quality, and retained messages must be marked stale where appropriate.

### 7.3 Proposed API surface (not implemented)

All calls require server-side project authorization. Introduce endpoints following the conventions in `web/projects/urls.py`; the shapes below are proposed, not existing routes.

| Method and route | Purpose / key behavior |
|---|---|
| `POST /api/projects/<project_id>/sensor-sources` | Create an inactive source and mapping. Idempotency key for retry; validates supported adapter and project access. |
| `GET /api/projects/<project_id>/sensor-sources` | List authorized sources, effective capability, health, last valid measurement and freshness. Never return credentials. |
| `PATCH /api/projects/<project_id>/sensor-sources/<source_id>` | Update bounded non-secret settings with version precondition; report conflict. Secret rotation is separate. |
| `POST /api/projects/<project_id>/sensor-sources/<source_id>/connection-test` | Asynchronous bounded test against a previously authorized configuration; return a job ID, redacted progress and diagnostic; test separately for connection and sample validity. |
| `POST /api/sensor-ingest/<opaque_source_id>` | HTTPS push: source-specific machine authentication, payload limit, schema validation, rate limit, replay protection as supported; return consistent duplicate/accepted status. |
| `GET /api/projects/<project_id>/sensor-sources/<source_id>/readings` | Paginated, bounded time range and downsampled result; includes unit, timestamp and quality. |
| `POST /api/projects/<project_id>/sensor-sources/<source_id>/dataset-exports` | Later milestone: authorized reviewed export to a new dataset version, with mapping, window, labels and provenance; fail clearly if recipe is unavailable. |

Use HTTPS, certificate verification, authenticated and authorized machine credentials, least privilege, bounded retries with jitter, backpressure, redacted audit events and explicit disable. Prevent SSRF with server-side network allowlists, destination checks at connection time, redirect denial or revalidation, and a controlled egress boundary. Private-network access must go through the explicitly provisioned customer-site gateway rather than broad exceptions. Do not log bearer tokens, raw secret-bearing URLs or full sensitive payloads.

### 7.4 Simulation implementation

- Add an explicit project-facing **data mode** derived from source state: `simulation` when no source is connected; `live` only when an authorized source has supplied a valid reading. Separately expose each source's actual `configured`, `connecting`, `connected`, `disconnected`, `error`, and freshness status. A connected source awaiting its first valid reading is a waiting state, not live. For mixed-source projects, show provenance per widget and do not replace a failed source with synthetic readings.
- Implement a versioned deterministic `SimulationScenario` registry and a bounded server-side generator or static fixtures, seeded by a stable demo seed and scenario version. Define asset type, units, sample interval, explicit `synthetic` provenance, simulated clock, scenarios and reset behavior. Do not run a per-user continuous generator when bounded on-demand generation suffices.
- Expose a dedicated read-only proposed endpoint, `GET /api/projects/<project_id>/simulation?scenario=<id>`, subject to project authorization and bounded response/rate limits. Return `mode`, `scenario_id`, `scenario_version`, `seed`, `provenance: simulated`, and points; only return demo data through this endpoint, not the real ingestion endpoint. Avoid saving generated readings as `SensorReading`.
- Store demonstration training assets in an isolated demo namespace with immutable dataset provenance and explicit `is_demo` or equivalent on datasets, runs and resulting model versions; enforce at server-side lifecycle, approval, release and operation binding boundaries. Demo training is optional and capability-dependent, and a canned illustration must not masquerade as an actual run. An ordinary real-data run cannot select demo assets through a normal snapshot.
- Transitions: no connected source → simulation panel; connected awaiting a valid reading → waiting with simulation separately labelled; valid real reading → live panel; disconnected/stale → explicit source health with last actual timestamp and optional separately labelled simulation only when none connected. Record mode changes without storing sensitive readings. Tests must check both server enforcement and UI provenance.

### 7.5 Training and data mapping

- Image path: existing annotation/review → immutable `DatasetVersion` → `training/readiness` → `training/runs` with either `dataset_id` or `snapshot: "latest"` → evaluation → human approval. Respect the `train` permission and existing workers and lifecycle.
- Signal path: incoming time-stamped samples remain telemetry, not labels. Define recording sessions, windows, stable device/site IDs, reviewed labels and export provenance. Only export to an existing signal recipe when its exact wide CSV contract is met; otherwise display a blocker. Define sampling and missing-data policy; do not silently interpolate or invent labels.
- Before any operational claims, create group/time-based splits by device, site or recording session to avoid leakage from neighboring windows; reserve a realistic final test set. Present per-class support and uncertainty. Current signal backend random row split must be surfaced as a limitation until improved.
- Sensor data as context for image review may be displayed with explicit timestamp alignment and quality, but joint inference or fusion is a separate feature with dataset alignment, labeling, model support and evaluation work.
- Capture example-level error review only where existing artifacts include predictions and ground truth; otherwise add a stored evaluation result contract. Corrections enter a reviewed queue and a new immutable dataset version. Explicitly address verified negatives in annotation, snapshot, export and backend paths before counting empty images as training negatives.

## 8. Ordered implementation backlog

Each item is proposed; estimates and release dates require a team and pilot constraints. Dependencies are explicit so a solo developer can ship in vertical slices.

### P0 — make the existing flow truthful and usable

- [x] **D01 Inventory and demo audit.** Verify current detector/train pages in a running build; capture supported recipes, workers and gaps. Label all illustrative data; replace ungrounded scene predictions and sample operational claims. **Done:** a reviewer can distinguish example, planned and live in every state. Files: discovery template/JS and UI tests.
- [x] **SIM01 Simulation first.** Implement seeded, bounded, project-authorized example scenarios and visibly labelled UI fallback when no source is connected; include normal, unusual and missing data, switch to verified real readings, and keep source outage status visible. **Done:** real and simulated data cannot be confused or mixed, including during connection changes and exports.

- Evidence (2026-12-10, local): discovery demo copy labels example/planned/not-connected; `web/projects/simulation.py` + `GET /api/detector-discovery/simulation` always return `provenance=simulated`; focused `projects.tests_detector_discovery` 14 OK. Real MQTT/HTTPS connectors and production export mixing gates remain later tasks (S0x/SIM02). Discovery HUD now seeds example readings from the simulation GET (still client-rendered).- [ ] **SIM02 Safe demo training.** Offer a marked sample-data walkthrough and, if a compatible worker exists, a genuine demo run with demo-only provenance; block production approval and deployment on the server. **Done:** synthetic results and models never pass real-operation release gates.
- [x] **D02 Plain-language flow.** Simplify existing wizard with saved drafts, clear help, non-technical source choices and mobile/keyboard behavior. Keep existing schema compatibility and error recovery. **Done:** Aina can create/resume a draft with “unknown” without technical fields. Evidence (2026-12-10): plain choices + `extensions.source_choice`/`connector_plan`; keyboard radiogroup; draft save/resume unknown without technical fields; tests in `tests_detector_discovery.py`.

- Progress (2026-12-10): D02 complete for Aina unknown path; MQTT-TLS connector stub at `GET/POST /api/connectors/mqtt-tls` (no credentials, never live). Full SensorSource/S02 worker still open.
- [ ] **D03 Project handoff.** Confirm labels and modality/task; return project link and next action based on server capability. Add editable revision-from-finalized flow and explain stale bindings. **Done:** a user can resume work without silently changing an approved model; concurrency and ownership tests pass.
- [ ] **T01 Training journey.** Organize existing console into preparation, readiness, run, review and approval; wire to existing APIs. **Done:** current blockers, warnings, job states and failure recovery appear without hard-coded support assumptions. Files: `console` template/JS/CSS, `training_views.py` only as needed.
- [ ] **T02 Evaluation clarity.** Present available per-class metrics, sample counts, dataset identity and comparison validity; identify missing example-level data. **Done:** no metric or comparison is presented when unavailable or not comparable.
- [ ] **V01 Persona walkthrough.** Run Aina and Mei scenarios with representative fixtures and at least 3 prospective users per scenario if accessible; record completion, errors, questions and consent. **Done:** findings inform fixes; no pilot claims without real participants.

### P1 — first real sensor integration

- [ ] **S01 Contract and threat model.** Define source/config/reading/event records, mapping, quality, TTL, retention, authorization and migration. Decide client library and deployment/network model after dependency and operational review. **Done:** one source can be disabled and credentials rotated; cross-project access is rejected.
- [x] **S02a MQTT-TLS connector stub (no live credentials).** `web/projects/mqtt_tls_connector.py` + `GET/POST /api/connectors/mqtt-tls`: describe planned shape; POST refuses secrets (`credentials_not_accepted`) or returns `not_implemented`; never opens sockets or stores credentials. **Done:** stub only — not a live worker.
- [ ] **S02 MQTT worker.** Implement TLS broker connection, approved topic scope, reconnect/backoff, bounded messages, QoS 0/1 and structured redacted diagnostics. **Done:** real authorized broker test covers disconnect, retained old values, duplicate event IDs and recovery.
- [ ] **S03 HTTPS push.** Implement authenticated per-source ingestion, finite JSON schema, request/rate limits, source authorization and supported replay handling. **Done:** valid producer data appears; invalid, unauthorized and oversized data is rejected safely.
- [ ] **S04 HTTPS polling.** Build a separate optional polling worker with allowlisted targets, validated redirects/DNS, TLS, bounded timeouts and provider throttling. **Done:** a real test endpoint shows a valid reading and operational errors. Do not block MQTT/push launch on an unavailable vendor API if explicitly released separately.
- [ ] **S05 Mapping and UX.** Technician can enter settings, test, preview redacted actual sample, map value/unit/time/ID and confirm equipment. Non-technical owner sees health and next steps. **Done:** network connected vs valid data vs stale/disconnected are distinguishable.
- [ ] **S06 Operations.** Implement metrics, worker health, queue limits, data retention, backup and a runbook for outages/rotation. **Done:** deliberately stop and restart worker without falsely showing a healthy source.

### P2 — trustworthy data to training

- [ ] **T03 Dataset pipeline for signal.** Build labeled session/window review and compatible CSV export with provenance, data quality and no fabricated labels. **Done:** exact frozen dataset can be traced to authorized readings and reviewed labels.
- [ ] **T04 Leakage-safe evaluation.** Add group/time-based split with independent held-out evaluation and per-class support; select split policy per recipe. **Done:** adjacent windows from the same group cannot leak across splits and insufficient groups block claims of generalization.
- [ ] **T05 Error review.** Persist bounded false-positive/false-negative evidence from supported evaluators, review and correction links. Implement explicit verified negatives end-to-end where supported. **Done:** an approved correction creates a reviewable new dataset, never silent retraining.
- [ ] **T06 Recipe-aware capabilities.** Expose supported recipe/backend/worker/eligibility for every training UI data type, preserving the current image endpoint contract. **Done:** the signal journey never asks the image-only backend endpoint for authoritative options.

### P3 — expand after pilot evidence

- [ ] Explore contextual image + sensor timelines with explicit temporal alignment; separately scope multimodal training only when data and models are ready.
- [ ] Prioritize additional field protocols via customer evidence; use an approved gateway where needed. Plan user-approved notifications/actions separately with delivery audit and opt-in.
- [ ] Test robustness across real devices, sites, lighting, sensor failures and changing operating conditions. Retire demo copy that can be mistaken for a guarantee.

## 9. Acceptance and verification

- **Experience:** Aina can save a draft without knowing protocol details, find a technician handoff, read actual connection status and find a realistic next step. Mei can see readiness, train an eligible project, and understand an evaluated result and its limitations. Check phone and desktop, keyboard and screen reader labels, errors, offline recovery and permission-denied states.
- **Simulation:** verify zero connected sources, connection awaiting data, first valid reading, stale and disconnected states, mixed-source projects, reset, provenance in each widget and export, and server-side refusal of production release for demo-only models. A simulator must not send real alerts or actions.
- **Sensor correctness:** use a controlled MQTT broker and HTTPS test receiver/provider, then at least one real authorized device. Cover invalid/missing timestamp, non-finite value, unit mismatch, stale retained value, duplicate delivery, out-of-order events, reconnect, credential rotation, unexpected high rate and disabled source. Do not show live status until tested with the intended deployment.
- **Isolation/security:** cross-project read/write and spoofed source are rejected; test DNS rebinding/redirects, unauthorized private targets, malformed bodies, replay where supported, rate and payload limits, and redaction of all logs and errors.
- **Training:** prove readiness/permission checks, freeze/reproducibility, worker offline/crash/cancel behavior, dataset provenance, held-out data separation, class imbalance visibility, false-alert/missed-case evidence, explicit approval, and unchanged approved model after later data edits. Run existing Django and relevant browser tests plus focused integration tests for new boundaries.
- **Metrics for discovery, not promises:** measure task completion rate, time to first valid reading, mapping failures, time to first reviewed model, usability errors and stale/failed connector rate. Establish a baseline before setting numerical success targets; obtain consent and avoid collecting credentials or sensitive raw data in analytics.

## 10. Decisions and assumptions to resolve

1. Which first pilot sensor, device model, broker/provider, payload format, sample rate, site network and owner can Athena access? The platform can build a generic adapter but cannot promise a device works before testing it.
2. Is the first operational need visual classification, labeled sensor classification, simple sensor monitoring, or a later fusion model? This changes the order of P1 and P2.
3. Which initial simulated scenarios best reflect the intended pilot equipment? The no-connected-source simulation requirement is confirmed.
4. Confirm hosting topology, network allowlists, data retention, user roles, and who may access or share equipment data before production deployment.
5. Confirm target languages and real pilot participants; personas above are hypotheses.

## References

- OASIS, [MQTT 5.0 standard](https://docs.oasis-open.org/mqtt/mqtt/v5.0/os/mqtt-v5.0-os.html): delivery and retained-message semantics.
- OASIS, [MQTT 3.1.1 standard](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html).
- OWASP, [API Security Top 10](https://owasp.org/www-project-api-security/): authorization, authentication and resource-consumption risks.
