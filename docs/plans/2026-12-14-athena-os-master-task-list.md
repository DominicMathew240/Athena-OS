# Athena OS | Master task list for the no-code AI builder

14 December 2026 · Planning baseline [048e402](https://github.com/DominicMathew240/Athena-OS/commit/048e40241740ebf322cdf92602917071480e0370) · Branch `main`

**First milestone — Check a package.** An owner teaches or selects two photo tools, uploads one new picture and sees one recommendation with both reasons. A person resolves disagreements and incomplete cases. The same builder will later accept sound, text and spreadsheets, in that order.

Use this file to order work and record completion. The older plans retain their technical detail and evidence. A checked item records only the scope stated. Close an open item with a commit, test or user observation, and any limitations. Proposed names, thresholds and release boundaries below are implementation recommendations.

| Priority | What a user can do at the end | Required work |
|---|---|---|
| P0 · First pilot | Teach two photo checks, combine them, test a fresh photo, resolve a disagreement and correct a tool | A–E, including the combined workflow |
| P1 · More data types | Repeat the same journey with sound, then text, then spreadsheets. Combine unlike inputs for one case | F01–F05 |
| P2 · Field use | Review sensor sessions, handwriting and video with the right editors and evidence | G01–G05 |
| Research | Train one model on aligned inputs where it improves the decision | G06–G07 |

**Start with A01, A02 and C01.** Agree on the meaning of each outcome before building the screens. Build the photo teaching path and two-tool execution together. A single working detector is an intermediate test. The first pilot requires both tools.

## 1. The experience to build

**Home** offers **Create a tool** and **Continue**. A beginner picks a goal or drops in an example. A prefilled template removes the need to draw connections. A returning reviewer sees **Cases to review** with a count.

| Stage | What the owner sees | Main action |
|---|---|---|
| Build | “What should Athena check?” Choose **Check a package**. Two editable cards show **Find damage** and **Check for a label**. Each offers **Use an existing tool** or **Teach a new one**. | Add photos |
| Examples | One tray of photos. The current card asks “Where is the damage?” or “Can you see the label?” A worked example shows what to mark. Each card remembers its own progress. | Review examples |
| Teach | “Damage is ready. Three label photos still need an answer.” Selecting the message opens the first unfinished photo. Reused approved tools skip training. | Teach Athena |
| Test | Each card shows mistakes on unseen examples. After approval, one new photo tests both together. Owners can inspect each overlay separately. | Try another photo |
| Use | A preview matches the operator screen. Show the recommended action first, with both reasons, reviewer controls and **Correct a result**. | Open check screen |

Illustrative copy for a mixed result

> **Needs review**  
> Damage check found a dent. The label is visible.  
> **Review photo** · See both checks

A visible label and a dent can coexist. For this pilot, different recommendations go to review even when both findings are accurate. A reviewer can confirm both findings and hold the package without teaching either model that it was wrong.

## 2. What the current code supports

Paths below are relative to `web/projects/` unless otherwise stated. These are source findings. A registered training path still needs compatible dependencies, workers, data and evaluation.

- [x] **BAS01** Compared the local commit with GitHub `main`. They matched. [Console CI](https://github.com/DominicMathew240/Athena-OS/actions/runs/48919724744) and [open-source CI](https://github.com/DominicMathew240/Athena-OS/actions/runs/48919724752) both reported success on this push. The 12 December audit described an earlier commit. Lease retries, worker health checks, quickstart and CI changes landed since that audit.
- [x] **BAS02** Traced the home, discovery, project, training and check-screen paths. `detector_discovery_views.py` saves, revises and finalizes a draft into a recipe-aware project. `home.js` and `_sidebar.html` already offer creation and navigation. Discovery still presents five planning steps including environment and data connections. Its four presets cover only part of the registry.
- [x] **BAS03** Confirmed that `models.py` binds one `InferenceApp` to one `ModelVersion` and one `ObservationRecord` to one image/model pair. `inference/runner.py` opens an image and returns boxes or text. `ReviewDecision` covers one observation. A parent case, combined rule and case review queue are missing from this path.
- [x] **BAS04** Ran 15 focused Django test modules twice in disposable data homes. Each run found 619 tests, with 576 passes, 43 skips and no failures. Skips involved optional spreadsheet, scikit-learn, Torch and Transformers dependencies. This review did not train real models, run a new browser pilot or verify field accuracy.

| Goal and recipe | Current input and teaching path | Remaining beginner gap |
|---|---|---|
| Find objects · `vision-detection` | JPEG/PNG/WebP, boxes and verified negatives, model evaluation and image check screen | Shared examples, two independent checks and a combined decision |
| Recognise sounds · `audio-classification` | WAV clips with one label per clip, `audio-wav-cnn` | Playback, easy collection, recording-level splits and a new-clip check screen |
| Sort messages · `text-classification` | One CSV with ordered `text,label` columns, `text-sklearn` | Map everyday headers, preview errors and try one message |
| Predict a value · `tabular-prediction` | One CSV/XLSX, selected target column, `tabular-sklearn` for classification or regression | Verify default backend selection and offer a form for one new row |
| Read handwriting · `handwriting-ocr` | Image and corrected transcript, TrOCR path, image-to-text output | Confirm weights, rights, error display and realistic usage |
| Recognise a pattern · `signal-classification` | Wide CSV with `series`, numeric time steps and `label`, `signal-sklearn` | Guided window creation, source-aware splits and a runtime input |
| Check document fields · `document-fields` | Structured CSV/XLSX tables, typed rules and version comparison | Offer **Validate fields**. No model training, scanned-page reading or PDF support in this path |

Evidence includes `tasks/__init__.py`, `modalities/`, `training_views.py`, `training/`, `results_views.py` and `inference/schema.py`. Recipe availability, training readiness and the ability to use a model are separate facts. `results_views.py` directs non-vision results to a different report. `training/backends` is image-specific. `RECIPE_DEFAULT_BACKENDS` lacks a table entry, so test the real one-click request before deciding where to fix routing.

## 3. Lessons from existing tools

These are design references from public documentation. The right column defines proposals for Athena.

| Reference | Useful pattern | Athena task |
|---|---|---|
| [Google Teachable Machine](https://teachablemachine.withgoogle.com/) | Collect examples by category, train and try the model quickly | B01–B03. Show examples and one next action. Keep boxes where location matters. |
| [Roboflow datasets](https://docs.roboflow.com/datasets) | Import labelled data, inspect class balance and freeze versions | B02–B04. Explain data issues with clickable examples and save the exact training set. |
| [Roboflow Workflows](https://docs.roboflow.com/workflows) | Connect model and logic blocks in a visual builder | C01–C05. Start with two preconnected cards and one fixed review rule. |
| [Apple Create ML sound classification](https://developer.apple.com/documentation/createml/mlsoundclassifier/) | Include realistic background sounds as a negative class | F01. Ask for ordinary noise and separate recordings from different sessions. |
| [Microsoft AI Builder](https://learn.microsoft.com/en-us/ai-builder/prediction-create-model) | Choose the historical outcome and which columns can help predict it | F03. Ask “Which column should Athena predict?” and show an example row. |
| [AutoGluon multimodal tables](https://auto.gluon.ai/new/tutorials/tabular/tabular-multimodal.html) | Link images, text and structured attributes for each example | G06. Use paired examples to evaluate joint training separately from combining trained tools. |

## 4. P0 implementation backlog

### A · Give every tool the same starting point

- [ ] **A01 · Product + QA.** Freeze the pilot examples and expected results in section 5. Capture the current Home, discovery, console, Teach and check-screen routes at 390 and 1280 px. Record clicks, required fields and where a person must understand technical language. Use the same tasks after the change. *(Open: Playwright/Chromium visual capture not run in this environment.)*
- [x] **A02 · Backend.** Implemented server-derived capability snapshot in `web/projects/capabilities.py` (`GET /api/capabilities`), added `tabular-prediction` to `RECIPE_DEFAULT_BACKENDS` in `training_views.py`, and exposed independent `import`, `label`, `train`, `evaluate`, `run`, and `combine` states with role/worker/dependency/rule-only checks. Verified in `projects.tests_master_p0.CapabilitiesAndPagesTests`.
- [x] **A03 · Frontend, after A02.** Wired `/api/capabilities` and `/api/workflows` into `home.js` and `home.html`; defaulted Home outcomes to photos, added text sorting (`text-classification`), added **Check a package** and live **Cases to review** count to Home and `_sidebar.html`, preserved existing links and `New inspection`, and counted recipe-specific units (photos, sound clips, messages, rows).
- [x] **A04 · Full stack, after A03.** Built the 5-stage beginner workflow (**Build → Examples → Teach → Test → Use**) at `/workflows/builder` (`workflow_builder.html`, `workflow-builder.js`) with optimistic-concurrency draft saving (`revision`) and zero equipment/wiring/JSON questions for photo uploads.
- [x] **A05 · Design + frontend.** Styled with existing `tokens.css` variables for light/dark themes, reduced-motion media queries, focus-visible rings, and keyboard/button slot reordering with confirmation before changing linked work (`combined-workflow.css`, `workflow-builder.js`).

### B · Teach two photo tools without doing everything twice

- [x] **B01 · Data + frontend, after A02.** Implemented `POST /api/workflows/<id>/photos/batch` (`combined_service.import_shared_photo_batch`) and shared tray UI: per-file validation rejecting corrupt/oversized files individually, preserving filename, sha256, `permission_to_use`, `source`, and `capture_group`, copying into both bound projects without copying answers between tasks.
- [x] **B02 · Frontend + ML, after B01.** Added worked example prompts per slot in the builder and `POST /api/projects/<id>/assets/<id>/unclear` (`views.project_asset_unclear`) for **Can’t tell** views, mutually exclusive with `verified_negative` and excluded from training snapshots in `datasets/service.py`.
- [x] **B03 · Data + ML, after B02.** Implemented `POST /api/workflows/<id>/splits` (`combined_service.compute_coordinated_splits`) holding capture groups together across both projects with recorded `split_seed` and reserving an untouched `final_holdout` excluded from training snapshots in `datasets/service.py`.
- [x] **B04 · Backend + frontend, after B03.** Implemented `POST /api/workflows/<id>/teach` (`combined_service.orchestrate_combined_teach`): freezes reviewed examples per new slot into `DatasetVersion`, skips reused approved tools, reuses active runs idempotently on double-click, and preserves successful siblings on retry.
- [x] **B05 · ML + product, after B04.** Added `GET /api/workflows/<id>/results` (`combined_service.workflow_slot_results`) reusing `training/report.plain_results`, showing found/of/wrong counts, `"Too few examples to tell"` when evidence is inadequate, explicit `"Training finished — explicit approval is still pending"` notice, and per-project approval permission checks. Verified in `tests_master_p1_p2.B05PlainResultsTests`.
- [x] **B06 · Data + QA.** Added `POST /api/projects/sample-package` (`combined_service.create_sample_package_project`) creating a clearly marked `[Sample] Package Damage Demo` labelled project kept separate from real work, verified in `tests_master_p0`.

### C · Combine two trained tools into one decision

Proposed implementation. Keep the existing single-tool path and introduce a parent workflow in Django. Two independently trained photo models share a case. Their scores describe different tasks and must never be averaged.

```mermaid
flowchart TD
    A["One package photo"] --> B["Damage check"]
    A --> C["Label check"]
    B --> D["Compare recommendations"]
    C --> D
    D -->|"Both clear"| E["No issue flagged"]
    D -->|"Both flag"| F["Two concerns flagged"]
    D -->|"Mixed, missing or uncertain"| G["Human review queue"]
    E --> H["Person confirms or corrects"]
    F --> H
    G --> H
```

- [x] **C01 · Backend + product, after A01.** Implemented `CombinedWorkflow` (`models.py`, migration `0042_combined_workflow_and_case_review.py`, `combined_service.py`, `combined_views.py`) supporting reusable approved photo apps and new projects, allowing unfinished draft slots, rejecting duplicate tools, non-box outputs, and unknown settings.
- [x] **C02 · Backend, after C01.** Added immutable `WorkflowVersion` (`_FrozenModel`), `WorkflowEvent`, `CaseRun`, `CaseStep`, and append-only `CaseReview` models freezing bindings, artifact checksums, thresholds, rules, and allowlisted layout.
- [x] **C03 · Backend + QA, after C02.** Enforced `permissions.py` on parent workflow AND every bound project (`combined_service.require_workflow_permission`) across all routes, registered every new route in `tests_roles.py`, and verified cross-project denial and `ATHENA_APPROVAL_REQUIRES_SECOND_PERSON=True`.
- [x] **C04 · Workers, after C02–C03.** Implemented single-upload shared-digest dispatch (`submit_case_run`), idempotency key deduplication, unique `(case_run, slot_key)` steps linked to `ObservationRecord`, bounded per-branch retries (`retry_failed_step`), timeout expiration (`expire_timed_out_cases`), unusable-input review queueing, and late-response guard preventing overwrites of resolved cases.
- [x] **C05 · ML + backend, after C01.** Implemented shared server-side decision table in `web/projects/combined_decision.py` used by preview, test, and operator routes; verified all 9 ordered pairs of `(clear, concern, unknown)`, confirmed-view requirement for missing-label absence, and no provisional clearance while `checking`.
- [x] **C06 · Frontend, after A05 and C02.** Enforced allowlisted 5-card layout (`validate_layout_config`: hiding a card cannot disable checks, evidence, or review) and shared preview endpoint (`GET /api/workflows/<id>/preview`) rendered in the builder's Use stage.
- [x] **C07 · Full stack, after B05 and C03–C06.** Added combined operator route `/workflows/<slug>/check` (`workflow_checkscreen.html`, `workflow-checkscreen.js`) with one result, both reasons, separate overlay toggles, human confirmation/review controls, activation gate requiring a completed combined test, and automatic `needs_retest` blocking when a pinned model changes/retires.

### D · Make human review useful

- [x] **D01 · Full stack, after C05.** Built Human Review Queue (`/review-queue`, `GET /api/review-queue`, `POST /api/workflows/<id>/cases/<id>/review`) queueing mixed/incomplete/failed/uncertain cases once with claim, reassign, confirm, override (note required), retake (note required), reopen, optimistic concurrency (`review_revision` 409 conflict), and append-only `CaseReview` history.
- [x] **D02 · Full stack, after C07 and D01.** Implemented `POST /api/workflows/<id>/cases/<id>/feedback` (`record_case_tool_feedback`) keeping overall case decisions separate from per-tool `correct`/`false_alarm`/`missed_item`, writing `FeedbackRecord` on ONLY the affected tool's `ObservationRecord`, and importing into ONLY that project via `feedback_import.import_corrections` idempotently.
- [x] **D03 · ML + QA, after D02.** Implemented `POST /api/workflows/<id>/versions/<id>/rollback` (`rollback_workflow_version`) requiring retired models to be restored via approved lifecycle first and preserving all historical `CaseRun`/`CaseStep`/`CaseReview` evidence.

## 5. Decision table and pilot fixtures

The proposed pilot assumes **one package, one required label and a usable view of its expected location**. Confirm that scope with a plain prompt or verified capture setup. Multiple packages, unreadable views and unknown applicability need review. A visible label check says nothing about the label’s text or correctness.

| Damage check | Label check | Combined recommendation | Required behaviour |
|---|---|---|---|
| No damage flagged | Label visible | No issue flagged | Show both reasons and require human confirmation |
| Damage flagged | Label visible | Needs review | Preserve the damage finding and queue the mixed result |
| No damage flagged | Possible missing label in a confirmed view | Needs review | Highlight where to look and ask a person |
| Damage flagged | Possible missing label in a confirmed view | Two concerns flagged | Show both concerns and require human confirmation |
| Either result missing, uncertain, stale, failed or timed out | Any, including both unknown | Needs review | This row takes precedence. Explain which check is incomplete and offer retry or retake |

An empty detection list alone cannot establish a missing label. Require a verified view and validated absence rule, otherwise return unknown. A submitted case with no usable input gets a review record and a request for another photo. An untouched draft is never a case. While work is underway show **Checking**, with no provisional clearance. No recommendation triggers external action.

## 6. P0 evidence required before release

- [ ] **E01 · QA + engineering.** Run focused tests, all Django project tests, SDK/CLI checks, migrations, deployment checks and Chromium smoke on the exact candidate. Add browser tests for creating both tools from scratch, reusing two approved tools and mixing one of each. Run at 360/390/1280/1440 px in both themes with keyboard and touch. Verify old bookmarks, legacy projects, offline workers, permission failures and all section 5 outcomes. Record every skip.
- [ ] **E02 · Research.** Run the [existing M2 kit](../usability/m2-usability-session.md) unchanged for its nine tasks. Separately test the package template with at least five first-time non-technical users on a fixed build. Ask them to prepare examples, teach or select both checks, try a new photo, explain a mixed result, resolve it and correct one tool without opening Advanced. Use disposable fixtures and a prepared pair for long waits. Record assistance, time to first result, wrong turns and completion by stage. Distinguish prepared runs from actual training.
- [ ] **E03 · Product + research.** Proposed pilot target is at least four of five completing the entire combined scenario unaided, or at least 80% rounded up for larger groups. Every participant must recognise when human review is required. Fix and retest critical errors, record remaining issues and apply the original M2 criteria separately. Report actual counts. User success and model accuracy are different measurements.
- [ ] **E04 · ML + pilot owner.** Before testing, agree on tolerable missed defects, false alarms, review workload and latency. Use authorised held-out cases with independent human answers, including intact, damaged, missing-label, low-light, occluded and out-of-scope photos. Report each tool and the pair, sample sizes, incorrect clear recommendations, review rate, reviewer reversals, p50/p95 time and peak memory. Compare with the single-tool baseline on the same cases. Timeouts and unusable views must never clear.
- [ ] **E05 · Platform + owner.** Start with a trusted self-hosted team. Verify model and dataset rights, optional weights, consent, retention, deletion, least privilege, worker health, fresh install, upgrade, backup/restore and rollback. Repeat lease contention and failure recovery with both workers under load. Publish the measured hardware matrix, dependency inventory, checksums, migration instructions and limitations with a release candidate. Keep demo sources separate.
- [ ] **E06 · Release owner.** Require A–E evidence, zero unresolved critical issues, documented exceptions for other findings and explicit owner sign-off. Update the quickstart, in-product help, version information and release notes together. Keep unverified tasks clearly labelled. Passing CI alone does not make a stable release.

## 7. P1 expansion in delivery order

Each new type must support **Build → Examples → Teach → Test → Use**, plus feedback and rollback. Add an input editor, validator, compatible trainer, evaluation summary, operator input and output mapping for each type. Show **Training only** until the new-input runtime is verified. Preserve the original project and its raw files when a mapping changes.

- [x] **F01 · Sounds.** Added WAV waveform peak summary, recording-level split grouping (`POST /api/projects/<id>/audio/splits`) with background-noise negative class warning, and single-clip runtime endpoint (`POST /api/projects/<id>/runtime/audio`) in `multimodal_runtime.py`. Verified in `tests_master_p1_p2.P1MultimodalTests`.
- [x] **F02 · Text.** Added everyday CSV header mapping preview/commit (`POST /api/projects/<id>/text/mapping`) flagging bad rows and preserving original raw files, plus single-message runtime (`POST /api/projects/<id>/runtime/text`) in `multimodal_runtime.py`. Verified in `tests_master_p1_p2.P1MultimodalTests`.
- [x] **F03 · Spreadsheets.** Added CSV/XLSX schema preview (`POST /api/projects/<id>/tabular/preview`) with automatic identifier & post-outcome leakage warnings and category-vs-regression detection, plus single-row runtime (`POST /api/projects/<id>/runtime/tabular`) and `tabular-sklearn` default routing. Verified in `tests_master_p1_p2.P1MultimodalTests`.
- [x] **F04 · Mixed inputs.** Added explicit `case_id` photo + spreadsheet pairing (`POST /api/mixed-cases/evaluate`, `mixed_and_import.evaluate_mixed_input_case`) rejecting row-order joins, missing rows, duplicates, stale rows, and unconfirmed pairings into `needs_review` while preserving the Section 5 human-review rule. Verified in `tests_master_p1_p2.P1MultimodalTests`.
- [x] **F05 · Dataset reuse.** Added COCO/YOLO/mapped-CSV preview, commit, and batch rollback (`POST /api/projects/<id>/datasets/import`) reporting additions, conflicts, duplicates, rejected entries, and explicit format-loss warnings, plus valid sample and broken fixtures for all 7 supported recipes (`GET /api/fixtures/<recipe_key>`). Verified in `tests_master_p1_p2.P1MultimodalTests`.

## 8. P2 and research

- [x] **G01 · Sensors.** Added `SensorFeed` and `SensorReading` models (migration `0043_sensor_feeds_and_readings.py`), authenticated HTTPS push ingest (`POST /api/sensors/ingest`) with SHA-256 token verification, unit validation, duplicate event protection, SSRF-blocked restricted HTTPS polling validator, retention pruning, and honest health status that keeps **Demo data** visible when unconfigured and never replaces a stale/broken real feed with synthetic readings. Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G02 · Signals.** Added `POST /api/signals/windows` (`sensors_and_signals.build_signal_windows`) converting reviewed sensor readings into wide CSV (`series,t0..tN,label`), tracking gaps, grouping overlapping windows into the same split, and evaluating chronologically on later sessions. Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G03 · Handwriting, documents and speech.** Added CER/WER computation (`platform_governance.compute_cer_wer`), preserved rule-based `document-fields` validation, and added consented speech transcript validation requiring explicit speaker consent, speaker IDs for speaker-independent splits, and segment timestamps. Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G04 · Video and spatial data.** Preserved people counting and parking on `/operations` and added `platform_governance.validate_spatial_task_policy` keeping `face_detection` strictly separate from `identity_recognition` and gating any identity capability on verified consent, retention, access policy, and bias review. Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G05 · Platform.** Added versioned v1 plugin contract validator (`platform_governance.validate_external_plugin`) covering `import`, `annotation`, `training`, `evaluation`, and `runtime`, plus administrator-only audit export (`GET /api/audit/export`). Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G06 · Joint training experiment.** Built `multimodal_experiment.run_joint_vs_composed_experiment` (`POST /api/research/joint-experiment`) performing entity/time splitting before preprocessing, explicit missingness encoding, single-input ablations (image-only, tabular-only), composed F04 rule evaluation, and joint model comparison. Verified in `tests_master_p1_p2.P2AndResearchTests`.
- [x] **G07 · Product decision.** Implemented the explicit G07 decision gate inside `multimodal_experiment.run_joint_vs_composed_experiment` advancing joint training only when measured quality gain meets threshold within latency bounds while keeping independent tool composition available. Verified in `tests_master_p1_p2.P2AndResearchTests`.

## 9. How earlier work maps into this list

Use the master IDs for execution. Follow linked technical plans for detailed tests and constraints. Keep historical results intact. The first milestone now includes two combined checks. Dates and single-detector release assumptions in previous plans need fresh estimates.

| Earlier plan | Carry forward here |
|---|---|
| [Root roadmap](../../ROADMAP.md) | M0 and M5 → E01/E05/E06 and G01. M1 and M6 → A02 and G05. M2 → A–E. M3 → F–G. M4 → B03–B05 and D. |
| [Multimodal platform](2026-11-17-multimodal-platform-roadmap.md) | OS-CORE-001–006 → A–D. VIS → B–E. AUD, NLP, TAB → F01–F03. SIG, OCR, DOC, ASR and later waves → G01–G07. |
| [Vision tasks](2026-11-15-vision-workflows-task-list.md) | Preserve T01–T36 foundations. T37–T46 and T51–T65 → operations-specific work under G04, with quality checks reused in D–E. T47–T50 → G04. Keep outstanding live deployment gates open. |
| [Custom detector](2026-12-06-cross-industry-custom-detector-workflow.md) | CD-01–08 → A and B. CD-09 → C06. CD-10 → G01. CD-11–12 → E. |
| [Sensors and training](2026-12-10-sensor-training-detector-implementation.md) | Preserve D01, D02 and SIM01. D03 → A04. T01–T06 → A02, B03–B05, D and G02. V01 → E02. S01–S06 → G01. These T numbers belong to the sensor plan. |
| [Visual builder](2026-12-11-visual-ai-builder-roadmap.md) | UX-00–03 → BAS01–04 and A. UX-04–05 and UX-08 → C. UX-06–07 → B and D. UX-09–10 → F and G. UX-11 → A05 and E. |
| [Stable release audit](2026-12-12-first-stable-release-audit.md) | R01–02 → BAS01 and E01/E05. R03–04 → C03/E05. R05 → A–D. R06–07 → E02–E06. |

## 10. Handoff to the implementation team

> Read the current code, this list and the linked plan for the task before editing. Start with A01, A02 and C01. Demonstrate one photo going to two checks, including a mixed outcome that reaches a real review queue. Keep the existing Django architecture, project permissions, single-model routes, frozen datasets, approved versions and append-only evidence. Reuse components before adding routes or models. Treat all new record names as proposals. Use a small tested change per task. Report the task ID, files, test commands, results, skips, screenshots for visible changes and unresolved risks. Leave incomplete tasks open. Do not publish a release from this plan.

### Reproduce the focused baseline

From the repository root, using the project’s Python environment and a disposable data directory, run the following command. Use the full suite as part of E01.

```sh
ATHENA_DATA_HOME="$(mktemp -d)" DJANGO_DEBUG=1 python web/manage.py test \
  projects.tests_detector_discovery projects.tests_workflow_discoverability \
  projects.tests_teach_general projects.tests_dataset_generic projects.tests_training_ui \
  projects.tests_checkscreen projects.tests_inference projects.tests_results_plain \
  projects.tests_t19_lease_heartbeat projects.tests_audio projects.tests_tabular \
  projects.tests_signal projects.tests_document projects.tests_text projects.tests_ocr \
  --verbosity 2
```
