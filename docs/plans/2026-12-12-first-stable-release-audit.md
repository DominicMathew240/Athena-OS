# Athena OS — First stable release audit and release gate

**Date:** 12 December 2026 (MYT). **Audited commit:** `aaa144a7cd7cacd9b26bd372215a3d6c7642bb28` (Improve visual AI tool creation flow). **Decision:** NO-GO for a stable release today; proceed into release hardening. Proposed initial stable scope is a single trusted self-hosted team's image detector workflow, not general-purpose SaaS or industrial automation. This is a recommendation for owner approval, not a published release.

## 1. Evidence and limits

- Local working tree clean at inspection. `git pull --ff-only` refused because `.git/FETCH_HEAD` is not writable in this environment. GitHub compare of exact local SHA against remote `main` returned `identical`, ahead 0, behind 0; the inspected code matches remote main at check time. No checkout, tag, push or release was performed.
- Repository inventory: 641 tracked files, 83 `web/projects/tests*.py` files, migrations through 0041. Reviewed relevant release/docs/CI, settings, roles, discovery, console, screen builder, inference schema, lease, connector, install and model terms. Not a line-by-line review of all 641 files or an external penetration test.
- Latest commit touches 12 files (592 additions, 54 deletions): outcome-first home/navigation, resume, discovery presets, advanced settings, recipe persistence, revision-from-finalized draft and tests. Previous [visual builder roadmap](2026-12-11-visual-ai-builder-roadmap.md) remains relevant; some tasks now partially implemented. No unrelated application files changed during this audit.

### Verified results

| Gate | Evidence | State |
|---|---|---|
| Open-source CI | [run 48910104116](https://github.com/DominicMathew240/Athena-OS/actions/runs/48910104116): 165 passed, 6 skipped; schema generation in sync; hygiene 3 passed; lint and current-tree secret scan green | Pass at exact SHA |
| Web CI | [run 48910104040](https://github.com/DominicMathew240/Athena-OS/actions/runs/48910104040): 2411 tests, 1 failed, 30 skipped (2380 passed); migrations/deploy checks skipped after test failure | **Fail** |
| Web failing test | [job 150422972131](https://github.com/DominicMathew240/Athena-OS/actions/runs/48910104040/job/150422972131): `tests_t19_lease_heartbeat.ExecutionLeaseHeartbeatElapsedTests.test_long_stage_with_heartbeat_survives_and_reaper_spares_healthy_run`, line 296: `failed != succeeded`, `database table is locked` | P0 reliability |
| Web CI other jobs | Dependency license gate, database-backed training-frame browser, container image build passed; general browser smoke skipped on push | Partial |
| Local focus | 184 tests passed: `projects.tests_detector_discovery projects.tests_workflow_discoverability projects.tests_t19_lease_heartbeat projects.tests_training_ui projects.tests_checkscreen` | Pass; does not erase CI failure |
| Local migrations/static/deploy | `makemigrations --check --dry-run` no changes; `collectstatic` 63 files copied/159 post-processed; `check --deploy --fail-level WARNING` no issues, 1 intentionally silenced check | Pass using isolated CI-like production settings, not staging proof |
| Local SDK/CLI | `pytest -q -p no:cacheprovider` stopped at collection: Pydantic missing (7 collection errors). Remote clean CI passed | Local environment incomplete |
| Local browser | `run_browser_smoke.sh chromium` blocked on OS permission to bind a loopback socket, before browser test | Not verified |
| Local quickstart | Unset DEBUG/secret/allowed hosts and run README migration command with `--plan`: `ImproperlyConfigured: DJANGO_SECRET_KEY must be set when DEBUG is disabled.` | **Fail** |

All local test runs used disposable `/tmp` data/static paths, and no live hardware, production data, deployment, full local 2411-test rerun or representative-user trial was used. Existing remote test counts do not establish accuracy, usability or safety.

## 2. Release scope / readiness matrix

| Feature | Current state and evidence | Recommendation |
|---|---|---|
| Projects, image labeling/review and immutable dataset versions | Implemented; console and API; COCO/YOLO export, explicit negatives and review infrastructure | Stable candidate after UX + real-data workflow and rights verification |
| Image model teaching, evaluation, approval, check screen | Implemented prototype; training workers, versioned models, preview/run, feedback and explicit approval; synthetic verified; human review required | First complete stable vertical slice; verify on representative authorized data |
| Photo inspection | Existing VLM connection/settings/report; depends on provider availability and suitability | Optional separate feature; test with supported endpoint or keep beta |
| Outcome-based creation | New templates, resume, advanced details and revised-draft flow; static availability labels and five technical steps remain | Finish UX before promoting beginner builder |
| Drag/drop builder | Four visual stages already exist in checkscreen UI, no general draggable widget layout in `checkscreen_builder.js`; strict `inference/schema.py::CONFIG_KEYS` excludes layout | Implement a small working builder with persist/render parity; or market as guided builder only |
| Audio/text/tabular/signal training | Registered recipes and prototype training/evaluation, not complete runtime apps for every modality | Beta labelling/training tools; do not imply fully deployable apps |
| Handwriting OCR | Text output mode in image check screen, separate TrOCR weight terms | Experimental/opt-in pending rights + end-to-end test |
| Document fields | Recipe has non-training path (`training_views.py`); comparison/evidence tools not general OCR training | Beta or explicit non-training tool |
| Operations / people counting / parking | Recorded-video draft, replay, geometry, execution workers, ledger, training-frame review; CI lease failure; verified replay is not continuous live runtime | Beta/private, gate operational claims |
| RTSP | Allow-listed single JPEG installer preview | Beta installer aid; not live tracking/counter |
| MQTT/HTTP | MQTT TLS stub explicitly `not_implemented`, simulation support; SDK folder/HTTP reference connector is not a live console telemetry integration | Planning-only/demo. Defer until actual connector + data quality + runtime work |
| Digital twin | Local GLB/glTF illustration without telemetry binding | Demo, not production twin |
| SDK/CLI | Public package version 0.1.0, contracts and reference examples, CI green | Independently experimental until API compatibility policy/packaging tests |

Do not remove existing beta code simply to ship; reserve beta capabilities behind clearly labelled navigation/flags and keep existing authorized routes discoverable. Stable image workflow should not depend on the beta operation worker or a network model download with unresolved terms. If operations stay enabled, the worker lock bug still needs a fix; only a tested isolated, disabled-by-default beta mode may justify deferring the operation-specific gate.

## 3. P0 blockers — release must not proceed without evidence

### R01 — Worker concurrency and reliable CI
- [ ] Investigate SQLite lock in `web/projects/operations/executions.py` (`_beat`, `checkpoint_progress`, `fail_abandoned_executions`, `ExecutionLeaseHeartbeat`, terminal lease fencing) and the failing elapsed test. Reproduce on CI and local file-backed WAL as well as Django test DB (shared-memory SQLite may behave differently); distinguish test timing/DB behavior from production. Do not assume a root cause yet.
- [ ] Make bounded transient lock handling correct, without weakening lease expiry, terminal commit fencing, idempotency or cancel behavior. Add contention, stale-owner, worker crash/recovery and reaper tests. Run elapsed test repeatedly (e.g. 20 times) under load; full suite green on RC. Never suppress failing tests merely to release.
- [ ] Make full Chromium browser smoke required for release candidates/tags, including changes merged directly to `main` (current `web-ci.yml` runs it only manually/on PR). Ensure migrations, deploy, dependency/license and image jobs run at exact RC SHA. Review all skips for supported scope.

### R02 — Clean installation and packaging
- [ ] Fix root `README.md` local quickstart: set/export `DJANGO_DEBUG=1` before migration; isolate data home, document first setup and all required worker extras/start commands. Verify actual fresh environment walkthrough and user-facing errors. `web/README.md` already has correctly ordered DEBUG export.
- [ ] `web/Dockerfile`, `docker-compose.yml`, `docker-entrypoint.sh`: verify both web and `WITH_AUTOLABEL=1` worker images, fresh Compose startup, migration, first-login, data persistence, health and model training offline/online (according to supported terms), intentional worker stop/restart and backup/restore. Current CI image job builds web image only; license job installs worker deps but does not prove worker container startup. Worker healthchecks are disabled in Compose; surface real readiness and last heartbeat in UI.
- [ ] Select and publish a supported install matrix (start Linux Docker on a specified architecture; Mac/Windows only after demonstrably verified). Pin/record runtime dependencies and base image digest for reproducibility; generate SBOM, checksums and immutable source/container artifacts. Test upgrades from supported previous DB version with media/model artifacts, restore drill and release rollback. Document disk/RAM/CPU/latency requirements from measurement, not guesses.

### R03 — Trust boundary and security
- [ ] The current permission model is role-based, not full tenant isolation. `permissions.py::role_of` falls back to console-wide role; `settings.py` defaults unassigned roles to labeler and second-person approval off. For first release scope to trusted single-team self-hosting; set deployment least-privilege defaults deliberately, confirm admin/account setup and document that project roles alone do not hide projects. Before unrelated companies share a server, implement and test organization/tenant membership isolation across all list/detail/assets/models/app/operation URLs and storage.
- [ ] Audit first-user setup/registration races, auth throttle, role changes, CSRF/CSP, uploaded file validation, URL/RTSP/VLM outbound restrictions, credential redaction, per-source authorization, limits, retention/deletion and backup. Existing security settings are strong baseline (`DEBUG` false, explicit hosts/secret, secure cookies, CSP; proxy boundary must be configured), not proof of security. Production settings `check --deploy` passed locally; repeat against actual staging config as [Django deployment checklist](https://docs.djangoproject.com/en/dev/howto/deployment/checklist/) recommends.
- [ ] Current-tree secret scan and dependency-license gate passed. Add vulnerability/dependency/container scan (not only licence compliance), triage findings, and publish disclosure process/support boundary; audit exports and operator-friendly recovery remain incomplete in roadmap. No secrets in examples or logs; authorized test fixtures only.

### R04 — Model/data rights and safety
- [ ] `docs/LICENSE_AUDIT.md` records unresolved CLIP weights/model-card and TrOCR weight concerns, and separate D-FINE/other model rights questions. CLIP default was deliberately retained by owner on 17 Oct, not clearance for downstream use. Current CLIP [model card](https://huggingface.co/openai/clip-vit-base-patch32/blob/main/README.md) puts deployment outside intended use. Do not treat code licence or green dependency gate as model-weight clearance. Owner/legal review must confirm supported models/datasets; recommend manual annotation and explicit opt-in/disable risky defaults for stable distribution, subject to owner confirmation. Validate first-run does not download unapproved models.
- [ ] Define data consent/provenance/rights, privacy and retention responsibility; approval gates, reviewed negatives, training split and source lineage; no safety-critical automated equipment action or production guarantee. Keep simulation and synthetic demo separate from real accepted evidence and release.

### R05 — One complete non-technical image workflow
- [ ] Reuse `home.html`/`home.js`, `_sidebar.html`, `detector_discovery.html`/JS/views, `console.html`/JS, `checkscreen_builder.html`/JS. Complete UX-01/02: goal-based templates and server-derived capability/role/worker status; collapse role/KPI/protocol/JSON unless necessary. Clarify revised draft is a new draft and whether finalizing creates a new project; never silently duplicate or mutate approved data. Preserve 409 conflicts and exact links across resume.
- [ ] UX-03/06: single project identity, Build → Examples → Teach → Test → Use; one next action; advanced backend/threshold/export controls available but not required. Handle zero data, insufficient reviewed examples, unsupported recipe, missing worker, cancellation and actual failed run. Show source provenance, not mock metrics.
- [ ] UX-04/05/08: constrained components (input, findings, required human review, supported notes/count if implemented), click/drag and keyboard/touch reorder; real save/restore/render; legacy apps remain compatible; strict schema validation and authorization. Do not claim drag/drop if only four fixed stage cards remain. Prefer completing existing schema/renderer rather than a new SPA or graph engine. If release is a *guided* builder, visual layout reorder may be deferred explicitly rather than falsely advertised.
- [ ] UX-07: model test shows correct alerts, missed cases, false alarms, test set/sample size, per-class results and uncertainty where actual evidence supports it; correction → reviewed example → frozen version → retrain → compare → deliberate approval → explicitly repoint screen. Preserve prior version and rollback. If no reviewed negatives or error evidence in specific recipe, say so and close gap for stable path.

### R06 — Acceptance based on actual people and data
- [ ] Create licensed sample image project plus short screen-by-screen demo. From clean install, invite five representative novice users (proposed pilot, consent) to create a tool, add/review examples, start eligible training, understand errors, test and use. Proposed usability target 4/5 complete without coaching, median ≤5 min to initial preview excluding training/upload; record actual timings, failure points and accessibility evidence. Test 360/390 px, desktop, both themes, keyboard, Chrome/WebKit/Firefox where supported, disabled users with consent.
- [ ] Independently held-out real authorized image sets for one named use case, group split by site/session where correlated, measure false/missed cases/class support and compute. Choose acceptance criteria with owner before evaluation; publish measured limits. Run full correction-to-new-model loop (roadmap M4 explicitly lacks real-operator trace), and manual recovery/rollback. Don't represent generated fixtures as representative performance.

### R07 — Version and public release process
- [ ] Current console `RELEASE_VERSION=1.13.0`; README calls it a release, local checkout has only tag `v1.7.0` (remote tag/release inventory not verified), SDK/CLI `0.1.0`, landing branch version manually surfaced. Do not reset shipped version to `1.0.0` or overwrite tags. Recommend `Athena OS — First Stable Release (1.14.0)` with `1.14.0-rc.1` then stable `1.14.0` **if API changes backward-compatible and remote names available**; if breaking changes, choose next major per [SemVer](https://semver.org/). Product marketing name can be V1 while internal version remains monotonic. Keep beta features separately marked; declare supported public API and versioning/deprecation policy.
- [ ] Audit remote tags/releases, decide maintenance strategy/compatibility, align version API/footer/health, README/landing/deployment, release notes, migration notes, packaged image labels and artifact hashes. RC gate: immutable exact SHA, full green CI, actual supported paths verified, zero unresolved P0, documented known limitations, owner sign-off. Create signed/verified tag/release only after explicit release authorization. Never publish an RC as GA or re-tag a prior version.

## 4. P1 after core stable (unless explicitly in launch claim)

- [ ] Real MQTT TLS / HTTPS push/poll, source health, authenticated worker, validated readings/retention, telemetry-to-reviewed-dataset bridge (prior [sensor roadmap](2026-12-10-sensor-training-detector-implementation.md)); no simulation substitution for stale real source.
- [ ] Continuous RTSP processing, actual camera/scene validation, real counting/tracking and recovery, model/runtime operational release (not replay), temporal splits. Validate each separately before promotion.
- [ ] Broader non-image app serving, supported model rights and capability gates, audio timelines, multimodal alignment, thermal/depth/point cloud as separate validated additions. Dataset round-trip import/export and migration tooling (exports exist, not general reimport).
- [ ] Plugin API compatibility and external contributor tests, maintained starter templates, localization, audit exports, additional OS/setup modes and community governance. Product telemetry opt-in with no raw private data; standard health and support workflows.

## 5. Critical path (planning estimate, not a commitment)

1. **Release freeze / RC baseline:** scope stable vs beta, fix R01 and R02, decide model defaults and security support boundaries (R03/R04). 2–4 focused engineering days excluding legal review, hardware or environment delay.
2. **First genuinely usable image tool:** R05 and integrated tests; preserve old flows. 4–8 engineering days if using existing pieces; layout schema/render parity can increase time.
3. **Pilot + clean install/upgrade:** R06, R02 restore, representative dataset and user feedback. 3–7 days subject to participant and fixture availability; fix any P0. No hard deadline until pilot results.
4. **RC → GA:** R07, full exact-commit CI and browser, signed-off scope and release notes/artifacts. 1–2 days if all gates pass. Do not wait for every experimental research module to mature; disclose limitations. Approximate 10–21 focused engineering days, excluding blockers and review.

## 6. Agent prompt for release-hardening work

Act as Athena OS release engineer, full-stack AI engineer and product designer. Read this audit, README, ROADMAP, prior visual/sensor plans and applicable AGENTS instructions. Verify remote and working tree without overwriting local changes. Before editing, read every targeted file and affected contracts/tests, record evidence and change map; no unrelated rewrites. Fix the failing CI lease regression first, then clean setup and reliability, then beginner image vertical slice. Keep all changes scoped; no false capability claims, no auto-promotion, no unsafe defaults, no secret logging. Treat the documented owner CLIP decision as risk acceptance, not clearance; obtain owner decision for changed defaults and scope. Preserve stable routes, dataset/model lineage, server access, CSRF/CSP, lease guards and immutable version records. Run targeted and full tests, browser smoke in allowed environment, container/worker startup, test upgrade/restore, and real approved pilot. Deliver per-R-ID status with exact SHA, test logs, screenshots, skipped/blocked reasons and go/no-go. **Do not tag, push, publish or declare stable until every applicable P0 gate passes and owner authorizes.**

## 7. Sources and tracked documents

- [Remote commit](https://github.com/DominicMathew240/Athena-OS/commit/aaa144a7cd7cacd9b26bd372215a3d6c7642bb28); [console CI](https://github.com/DominicMathew240/Athena-OS/actions/runs/48910104040); [OSS CI](https://github.com/DominicMathew240/Athena-OS/actions/runs/48910104116).
- `README.md`, `ROADMAP.md`, `web/README.md`, `web/DEPLOYMENT.md`, `docs/LICENSE_AUDIT.md`, `.github/workflows/{ci,web-ci}.yml`, source paths cited above. Roadmap checkbox count at review: 13 marked done / 40 unchecked, **not** a completion percentage measured from code; some items partly implemented, others beyond first release.
- [CLIP model card](https://huggingface.co/openai/clip-vit-base-patch32/blob/main/README.md), [Django deployment checklist](https://docs.djangoproject.com/en/dev/howto/deployment/checklist/), [Semantic Versioning](https://semver.org/).
