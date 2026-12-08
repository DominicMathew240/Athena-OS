# Cross-industry custom detector workflow: implementation and execution plan

Date: 6 December 2026
Status: initial planning workflow implemented; it remains planning-only, and no pilot outcomes are claimed.
Audience: product, design, engineering, security, QA, and industry pilot owners.
Related: [vision workflow build plan](2026-11-15-vision-workflows-build-plan.md), [task list](2026-11-15-vision-workflows-task-list.md), and [model quality guide](../guides/model-quality.md).

## 1. Objective and boundaries

Provide one reusable four-stage discovery workflow for users in any industry who want to define a custom detector and its operational context. The output is a versioned, validated specification that connects the user's decision, assets, observable signs, sources and intended actions. Industry packs offer editable suggestions; they do not create separate hard-coded workflows. A user can save a draft, review the input → processing → output design, and then enter the existing project, dataset, training, review and check-screen journey where supported.

The first delivery is a **planning and detector-setup experience**, not a promise that every sensor, protocol, dashboard, or automation is operational. An observed condition, a model's detection and a diagnosis of a failure are different things. Suggested sensors, failure modes, thresholds, and layouts must be reviewed by qualified users and validated on site. Unsupported inputs and outputs remain visible as planned, with a clear owner and next step; they never silently simulate connectivity.

**Target outcomes:** less ambiguous detector setup; reusable cross-industry context; a reviewable I/O wiring design; a smooth transition into existing training; and clear evidence of readiness before a detector or action is deployed. Targets and baseline measurements are defined in section 11, not asserted as achieved.

## 2. Existing foundation and gap

Source inspection on 6 December 2026, without a live browser, deployment, model run, or equipment test:

| Existing source | Present foundation | Implication |
|---|---|---|
| `web/projects/urls.py`, `views.py`, `forms.py` | `/detectors` and `/api/projects`; project creation uses `ProjectCreateForm`. | Add an entry and separate discovery draft flow, preserving current project API callers. |
| `web/projects/models.py` | `Project` stores modality, task, recipe and labels; project has no structured detector discovery specification. | Add a related specification and revision history; do not conflate image `Asset` records with physical equipment. |
| `web/projects/modalities/` and `tasks/` | Modality and task registries already exist, including image, text, table, signal, audio and document components. | Reuse and assess each existing capability; a registry entry alone does not establish end-to-end readiness. |
| `web/projects/models.py`, `inference/schema.py` | `InferenceApp` is a configured check screen for an approved model on uploaded images. | Extend existing validated configuration only when its data bindings and execution exist; no unrestricted generated HUD code. |
| `web/projects/models.py`, `operation_views.py`, `operation_preflight.py` | Private operation drafts, versioned operation components and preflight checks exist. | Reuse their lifecycle and security patterns where appropriate; binding a specification to an operation requires explicit scope and authorization. |
| `web/projects/live_rtsp.py`, `live_rtsp_views.py` | Controlled RTSP/RTSPS one-frame preview, host approval and credential-related safeguards exist. | Reuse for its existing purpose; preview is not continuous video, radiometry, or a general telemetry connector. |
| `web/projects/destinations.py`, `permissions.py`, `credentials.py` | Destination checks, role/capability checks and credential handling exist. | Extend established controls rather than inventing parallel bypasses. |
| `web/projects/vision/`, `models.py` (`AIConnection`) | Vision-language connection exists for inspections. | A detector/HUD synthesizer was not established by this review; build a separate, bounded recommendation service only after validating the provider and data handling. |

The earlier vision-workflows plan is a useful dependency, but its dated observations must be rechecked against the current implementation during each delivery phase. This plan does not claim current protocol support merely because an example appears below.

## 3. Shared user journey

**Entry and persistence.** On Custom detectors, select **Create custom detector**. Create a private, resumable discovery draft, with Save and exit, Back, field-level errors, keyboard accessibility, and clear draft status. Existing projects remain usable without migration of their content. Permit blank optional fields and explicit “unknown”; do not invent an answer. Required information is checked before finalization, not before a user may save a draft.

1. **Role and decision goal.** Capture role, industry/domain (select or custom), the decision to support, KPI and its unit/time window, urgency, and who reviews or acts. Ask for a concrete decision such as “prioritize electrical inspections,” not a vague promise to prevent all failures. Offer examples matched to industry; free text is always possible.
2. **Asset and failure mode.** Add one or more physical assets, optionally a location and subcomponent; for each, record relevant failure modes, observable evidence, target classes and exclusions. Distinguish a visually detectable symptom from inferred root cause. Record what the detector should output and how a human will validate it. Existing project labels are derived only from user-confirmed target classes, not automatically from failure names.
3. **Environment and capture.** For each asset/evidence pair, record deployment conditions, existing or proposed sensors/cameras, modalities, coverage, sampling needs, constraints, and who supplies equipment. Offer explicit unknown and “not available.” For radiometric measurement capture calibration, emissivity, reflected temperature and environmental considerations as validation needs; an RGB image or ordinary thermal palette does not establish temperature.
4. **Data in and data out.** For each source, record source type, protocol, approximate rate, data format and system owner. For each intended output, record destination, event, intended recipient, action, human approval, and delivery criticality. At discovery, do not request passwords or connect to networks. Separate HUD transport, enterprise API and storage; they have different prerequisites.

**Review → create.** Show an editable Input → Processing → Output diagram, missing evidence, capability status per item (`available`, `needs configuration`, `planned`, `unsupported`, `unknown`) and responsible owner. Recommended defaults show their provenance and are explicitly confirmed or edited. Example ports are optional, configurable transport-specific hints, never firewall instructions or proof of connectivity. The review offers: save draft; create a detector project using validated name, modality, task and confirmed labels; or return to a stage. Record the confirmed specification revision attached to the project. Creating a project does not train a model, activate a camera, publish a screen or send alerts. Give the next relevant action: import examples, label, review, freeze a dataset, train, evaluate, approve, and configure an eligible check screen.

**Changes after creation.** Users can revise a specification. Each confirmed revision is immutable; the editable draft references a prior revision. Explain which project, model, source, operation or screen bindings may be stale; never silently change an approved model or released operation. Existing owner/project permission rules apply at every API and page boundary, with no new sharing implied.

## 4. Cross-industry pack and protocol catalog

Keep common fields, validation, review and approval identical. A versioned pack contains bounded suggestions, explanation, known limitations and references, never secrets or executable code. Packs are product configuration with review and tests, not assertions of device compatibility. Custom industry and custom assets/protocols remain possible. Capture whether each entry is user supplied or suggested.

| Pack | Decision and examples of assets | Candidate evidence and input | Example output; qualification |
|---|---|---|---|
| Building operations | Prioritize inspection of switchgear, pumps, lifts or HVAC. | Radiometric thermal/RGB, vibration, current, BMS; RTSP, BACnet or Modbus where the actual equipment supports them. | Triage and proposed CMMS work order. Hotspot readings depend on suitable radiometric camera, calibration and access. |
| Solar | Triage PV module, inverter or electrical enclosure inspection. | RGB/thermal imagery, inverter telemetry and irradiance context where available. | Inspection queue; thermal interpretation depends on weather, load, view and ground truth. |
| Agriculture | Review crop stress or irrigation equipment. | Field imagery, soil/weather or pump readings with location and capture conditions. | Scouting task; image appearance alone does not prove a disease or water deficit. |
| Manufacturing | Review conveyor, motor or product defects. | RGB, vibration, PLC or meter data appropriate to the application. | Human-reviewed quality or maintenance issue; production-line controls require separately validated safety systems. |
| Oil and gas | Prioritize inspection of pumps, pipes or facilities. | Suitable optical/thermal/acoustic and instrument data, subject to site classification. | Escalation for human review; intrinsic safety and hazardous-area approvals must be verified for the exact equipment. |
| Other/custom | Any user-defined decision, asset and evidence. | User-defined source and protocol, subject to actual capability. | User-defined destination and human action, with no inferred support. |

A versioned catalog separates (a) field protocols BACnet/IP, BACnet MS/TP, Modbus TCP/RTU, OPC UA, PROFINET, EtherNet/IP, KNX and LONWORKS; (b) IoT transport MQTT/MQTTS, LoRaWAN and BLE; (c) video RTSP, ONVIF and WebRTC; (d) application delivery WSS/SSE, HTTP APIs/webhooks and messaging; and (e) storage APIs for time series and objects. These names are **candidates**, not built adapters. ONVIF discovery/control is distinct from RTSP media; LoRaWAN requires appropriate gateway/network infrastructure; TimescaleDB is PostgreSQL-based and is not inherently an InfluxDB line-protocol endpoint. Transport, authentication, port, encoding, device support and actual connector status must be recorded independently. Never infer a usable connector or security setting merely from an industry selection.

## 5. Specification contract

Recommend a dedicated `DetectorSpecification` related to `Project` plus a draft and immutable `DetectorSpecificationRevision` records, rather than putting all state in an unversioned JSON field on `Project`. A draft may exist before a project, with an explicit creator and a nullable project reference; a finalized revision links to a project. Enforce exactly one current editable draft per chosen scope, transactional finalization, and optimistic concurrency (`revision`/ETag and 409 on stale write). Exact table names are implementation choices; reuse existing immutable/versioning patterns. Include a documented migration and down-migration where safe. Legacy projects remain valid with no specification and can opt in; do not fabricate discovery answers or introduce a blocking prerequisite to existing project APIs.

Use one server-owned, versioned schema and validator; generate or share its client representation rather than maintaining independent divergent rules. Django validation is sufficient; introduce Pydantic only if the team establishes a clear need and compatible dependency. Draft validation permits incomplete fields; final validation checks minimum context, stable IDs, enumerated values, field lengths, unit/rate validity and cross-references. Bound request size, array sizes, depth and strings; reject unknown keys except a bounded, defined custom extension area. Preserve free-text as untrusted data. Do not store credentials, embedded URL passwords, tokens, or sensitive media in the specification or prompt. A schema migration reader explicitly upgrades older supported revisions without rewriting historical evidence.

Illustrative **shape**, not a completed schema or a claim of working integrations:

```json
{
  "schema_version": "1.0",
  "pack": {"id": "building_operations", "version": "1"},
  "persona": {"role": "O&M supervisor", "decision_goal": "Prioritize switchgear inspections", "kpi": {"name": "unplanned downtime", "unit": "hours", "window": "month"}},
  "assets": [{"id": "asset-1", "type": "switchgear", "failure_modes": [{"name": "overheating", "observables": ["thermal anomaly"], "confirmation": "qualified inspection"}]}],
  "sources": [{"id": "source-1", "asset_ids": ["asset-1"], "modality": "thermal", "protocol": "RTSP", "rate": {"value": 1, "unit": "frame/s"}, "capability_status": "unknown", "credential_ref": null}],
  "processing": [{"asset_id": "asset-1", "type": "visual_review", "model_binding": null, "threshold": null}],
  "outputs": [{"id": "out-1", "type": "work_order", "transport": "https_webhook", "approval": "human", "capability_status": "planned"}],
  "review": {"confirmed_by_user": false, "confirmed_at": null}
}
```

`capability_status` is computed server-side from the deployed capability registry and authorization, not trusted from clients or the LLM; stored snapshots retain catalog version and the status at review. Rate units and dimensions are explicit; timestamps are UTC; optional site timezone is display metadata. Configuration references must be authorized, scoped, and validated separately. Calibration, threshold, evaluation data, retention and ownership are structured where relevant. Define semantic field mappings to existing project modality/task/labels, `OperationDraft`, approved `ModelVersion` and `InferenceApp`; do not automatically bind or publish across access scopes.

## 6. Architecture, recommendations and HUD

**Layers:** wizard UI → authenticated discovery API → validation/version service → industry/capability catalog → recommendation compiler → deterministic review and project handoff. Keep connector execution, model training, runtime monitoring and outgoing actions in their existing or separately built services. No network activity results from saving a discovery draft.

**Recommendations:** Start with deterministic catalog rules keyed by confirmed asset, evidence and modality. Optionally add an LLM for plain-language suggestions only, through an explicitly configured provider. Pass the minimum user-approved specification, catalog subset and supported schema; protect against prompt injection by treating user text and provider output as data. Validate structured output, restrict IDs to catalog/widget allowlists, discard unsupported or unsafe recommendations, label confidence/provenance, and provide a deterministic fallback on timeout, invalid output or no provider. Do not generate or execute arbitrary HTML, JavaScript, shell, SQL, protocol configuration, thresholds or network requests. User confirmation is required before applying any suggestion. Log decision metadata and version, not secrets or raw sensitive payloads; document provider retention and data-transfer consent before external calls.

**HUD:** Map a confirmed specification to a versioned, allowlisted declarative screen proposal. Initially reuse current `InferenceApp` settings and image check-screen capabilities only where bindings actually exist; unsupported trend, thermal, waveforms, streaming and dispatch widgets appear as planned, not active. A later screen renderer must validate each widget and its authorized source, show missing/stale data and time of last observation, and offer an honest fallback. A proposed human-approved action is not an active webhook.

## 7. Integration and safety execution design

Adapters are later independently delivered products with a defined capability contract: configuration schema; access and network boundary; source identity and timestamps; units and data quality; supported rates; health/heartbeat; retry/backpressure; diagnostics; and supported deployment topology. First select one pilot input and one output based on real site access. Existing one-frame RTSP preview is eligible for a vision-oriented pilot; BACnet/Modbus and CMMS are design candidates until built and verified. Never expose OT networks directly to the browser or open ports automatically; use a site-controlled gateway and read-only permissions where feasible.

For any future action connector: explicit activation and least privilege; approved destinations; SSRF-resistant DNS/IP and redirect handling at connection time; TLS certificate verification; encrypted secret references and rotation; action-specific authorization; idempotency keys; bounded retries/backoff and dead-letter handling; delivery audit without secrets; disable/rollback controls; duplicate and failure visibility. Keep work-order creation and notifications human-approved until a separately approved policy and site test establish automation eligibility. Alerting is advisory, not a safety interlock. Health must show stale, missing, disconnected and degraded data distinctly; no synthetic values in production.

## 8. Implementation workstreams and execution gates

Effort below is an **initial planning estimate in engineering weeks**, not a commitment or elapsed schedule. Work can overlap only after dependencies and ownership are agreed; staffing, real equipment, data governance and connector access may change the critical path.

| Phase | Work and likely ownership | Dependencies and exit gate | Estimated effort | Expected deliverable |
|---|---|---|---|---|
| 0. Discovery and baseline | Product + domain owner + engineering inventory current project creation, capabilities, permissions, operation release and user needs; select pilot and record baseline. | Confirm at least one named pilot owner, representative workflow and deployment constraints; mark every capability by verified status. | 1–2 weeks | Approved scope, capability inventory, baseline and scenario fixtures. |
| 1. Contract and persistence | Backend: specify schema, draft/revisions, migrations, authorization, audit and API; implement version conflict handling. | Security review; migration/backward compatibility and access isolation pass. | 2–3 weeks | Resumable, versioned spec without changes to legacy project behavior. |
| 2. Shared wizard | Frontend + backend: four stages, save/resume, accessibility, review/wiring preview and project handoff; pack registry. | Phase 1 and agreed UX; keyboard/mobile and failure/recovery checks pass. | 2–4 weeks | Same setup journey works for building, solar, agriculture and custom fixtures. |
| 3. Recommendations and screen proposal | Backend + product: deterministic recommendations, capability registry and supported screen mappings; optional bounded LLM behind a flag. | Phases 1–2; malicious/invalid output tests, data policy review, deterministic fallback. | 2–3 weeks | Reviewable suggestions with provenance and no generated executable code. |
| 4. Pilot input/output | Integration + security: choose and implement or validate one actual input and one human-approved output; supervised runtime, health and operational runbook. | Site permission and network/security review, available equipment, agreed success criteria; no automatic production action. | 4–8+ weeks per pair | One evidence-backed adapter path with simulator, site test, audit, rollback and failure handling. |
| 5. Field validation and release | QA + domain owner: realistic labeled data, operator acceptance, reliability and recovery, staged rollout and rollback. | Prior phases; agreed go/no-go thresholds and named accountable sign-off. | 2–4 weeks plus data collection | Pilot report, measured model and workflow outcomes, limitations and release decision. |

**Milestones:** M1 after phases 0–2: setup and planning only; M2 after phase 3: reviewed recommendations and supported screen proposal; M3 after phases 4–5: one explicitly named, verified pilot integration. Other protocols and industries gain actual runtime support only through their own adapter and validation gates. Phase 3 may run without any LLM; it must not block the first setup release.

## 9. Detailed backlog and acceptance criteria

| ID | Task | Acceptance evidence |
|---|---|---|
| CD-01 | Inventory creation UI, role matrix, supported modalities, existing operation/check screen contracts and dependencies. | Each capability lists owning code, test and status; unknowns have an owner. |
| CD-02 | Specify schema, pack/catalog versions, unknown semantics and revision lifecycle. | Example valid/invalid fixtures and upgrade rules reviewed; no unverified defaults promoted as fact. |
| CD-03 | Add draft/revision persistence, migration and transactional creation. | Legacy projects unchanged; retry does not duplicate projects; stale edit returns conflict; revision is immutable. |
| CD-04 | Add scoped draft/revision APIs and authorization. | Anonymous, cross-user and lower-role attempts rejected; CSRF, size and validation errors covered; secrets never returned. |
| CD-05 | Build four-step responsive accessible wizard. | All stages, custom industry, multiple assets, unknowns, save/resume and error recovery work using keyboard and at supported sizes. |
| CD-06 | Implement catalog, provenance and deterministic recommendations. | Four named packs plus custom use one engine; unsupported items never appear enabled; unconfirmed suggestions remain suggestions. |
| CD-07 | Build review and wiring preview. | Each edge and missing dependency is editable; labels describe current capability; no network traffic on preview. |
| CD-08 | Create project and link revision; preserve existing create endpoint. | Confirmed labels map correctly; existing creation clients and old projects work; failures roll back cleanly. |
| CD-09 | Constrained screen proposal and optional model suggestions. | Only validated supported widget configs are accepted; provider failure and hostile output fall back safely; no secret in request/log. |
| CD-10 | Select, implement and separately activate pilot source/output. | Site-approved test establishes real ingest and human-approved delivery, recovery, idempotency and audit; unknown capabilities remain inactive. |
| CD-11 | Evaluate real-world performance, operator workflow and operations. | Held-out site data, failure slices, observed task completion and pilot sign-off are recorded against agreed thresholds. |
| CD-12 | Documentation, feature flags, launch and rollback. | Operators can distinguish plan from active system; migration/backup and disable/rollback rehearsed; support ownership assigned. |

## 10. Verification, deployment and operational readiness

- **Contract and migration:** test incomplete drafts versus final validation, limits, reference integrity, schema version upgrades, immutable history, duplicate/retried requests, concurrent edit conflict, transaction rollback and legacy clients/projects. Run the relevant Django migration and project/role tests on a disposable database.
- **Security and privacy:** test role and ownership isolation, CSRF, secret redaction, malicious URLs, private-network and DNS rebinding/redirect cases for future connectors, prompt injection, unauthorized references, unsafe widget payloads, and audit integrity. Verify approved egress rules and encrypted credentials against deployment configuration.
- **Wizard and accessibility:** real-browser tests for create/save/resume/back/review, custom and multiple-asset paths, missing data, failed request, stale revision, keyboard/focus, accessible labels and mobile layouts. Test screen readers and devices with operators before claiming accessibility compliance.
- **Integrations:** use deterministic fake adapters for unit and end-to-end tests; then a controlled site test against real equipment, realistic disconnections, duplicate delivery, retry storms, device restarts, bad clocks and unavailable destinations. Simulated results must be labeled and must not be mixed with field results.
- **Models and operations:** use representative, consented and independently labeled real data with site/time splits, documented class prevalence and difficult conditions. Report precision, recall, false alarms per operational unit, missed critical events, latency and data coverage with denominators and confidence intervals where feasible; compare against human-reviewed ground truth. For thermal, verify radiometry and calibration independently. Test review and rollback, not just model inference.
- **Release:** feature-flag discovery and any connector separately; back up the database, migrate on staging, check preflight, deploy to a limited group, monitor error, completion and connector-health metrics, and disable via flags if regression occurs. Describe schema compatibility for rollback; do not drop newly collected data. The pilot owner, security owner and product owner sign the go/no-go decision.

## 11. Outcomes, measurement and decision rights

The following are **proposed pilot targets**, to be calibrated against the phase-0 baseline and agreed before implementation; no measurement has yet been taken. Define a cohort and observation period, including abandoned starts, before comparison.

| Outcome | Measure and data source | Proposed acceptance for initial pilot |
|---|---|---|
| Common workflow usable across industries | Facilitated completion of a defined scenario in building, solar, agriculture and custom; record stages and failures. | At least 4 representative participants per scenario cohort or an explicitly documented smaller feasibility study; at least 80% complete without engineer intervention, with all critical errors resolved. |
| Setup quality | Human review of finalized specifications against an agreed checklist for role/decision, asset/evidence, capture and I/O. | At least 90% of reviewed finalized specs include correct, user-confirmed required context; report sample size and unknowns. |
| Honest capability communication | QA traceability of every selected source/output to actual capability registry and screen. | 100% of tested unsupported or unavailable items visibly labeled; no connection or action on discovery alone. |
| Reliable draft and handoff | API/browser tests plus pilot logs for save, resume, duplicate submissions and project mapping. | No lost confirmed specification or duplicate project in tested retries; 100% of blocking failures recover with a clear next action. |
| Useful pilot monitoring | Real-world evaluation for the selected asset, source and detector; validated against human-labeled ground truth. | Domain owner agrees precision/recall, missed-critical-event, false-alarm, coverage and latency limits **before** measurement; report results and failure slices. No universal numerical accuracy claim. |
| Safe action delivery | Audit and controlled endpoint logs for explicitly approved test work orders. | 100% of tested actions require stated approval; no unintended network calls; duplicate/retry, failure and rollback scenarios pass. |

Product owns workflow completeness and operator acceptance; engineering owns persistence, runtime, observability and recovery; security/site IT owns access, credentials and network approval; the domain owner owns physical safety, thresholds, ground truth and operational suitability. A pilot can proceed only when the accountable owners accept unresolved risks. An industry pack is not evidence of an approved deployment in that industry.

## 12. Decisions to resolve before the integration phase

1. Which first site, industry, asset and decision have a willing operator, accessible data and measurable outcome?
2. Which single source and destination can be tested safely with site authorization, and is a gateway available?
3. Who owns the deployment, operator permissions, secrets, retention, external AI data-transfer policy and support?
4. What are the operating costs and latency constraints, and what baseline data is available?
5. What error rates, coverage, human approval and rollback criteria will the domain owner accept for that specific use case?

Until these are answered, phases 1–3 can produce a reviewable setup and planning experience using representative fixtures; live integrations and claims of performance remain gated.
