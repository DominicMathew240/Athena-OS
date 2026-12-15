# Athena console (Django)

The Athena console is the self-hosted web UI for projects, image import, bounding-box labelling, and
model-assisted auto-labelling with human review, written in plain language for non-specialists. A JSON API
freezes the reviewed boxes into numbered dataset versions and exports them as COCO or YOLO zips; a "Make a training set" panel
covers saving a snapshot and downloading it. A prototype "Teach the computer" part trains a detector on CPU, shows plain-language
results and lets check screens use an approved model (all verified on synthetic data only; see Implemented and Not implemented).
Sign-in is required for every page and API route.

- **Deploy it:** see [DEPLOYMENT.md](DEPLOYMENT.md) (Docker Compose, environment reference, backups, model licences, known limits).
- **Export a dataset:** see [../docs/guides/data-export.md](../docs/guides/data-export.md) (the API; the console panel covers the common steps).
- **Run it locally:** below.

## Run locally

Use Python 3.12–3.14 (Django 6.1's supported range). The project has also been run on 3.15, which Django does not yet list.

```bash
python3.13 -m venv .venv-web && source .venv-web/bin/activate
python -m pip install -r web/requirements.txt numpy   # numpy is only needed by the tests
export DJANGO_DEBUG=1                                  # development mode: loopback hosts, no HTTPS redirect
set DJANGO_DEBUG=1                                    # development mode for windows
python web/manage.py migrate
python web/manage.py createsuperuser
python web/manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/> and sign in. Without `DJANGO_DEBUG=1` the app runs in production mode and
refuses to start without `DJANGO_SECRET_KEY` and `ATHENA_ALLOWED_HOSTS`.

Data lives in `~/.athena-os/` (`projects.sqlite3`, `media/`); set `ATHENA_DATA_HOME` to move it.

### Digital twin preview

The collapsed preview on Operations starts with a generic illustrative scene and no connected telemetry. It can open
a self-contained GLB or glTF file (up to 50 MB) locally in the browser, rotate it and reset the view. The file is not
uploaded or saved; choose it again after a reload. External resource files/URLs and compressed decoder extensions are
not supported. The preview is not a live digital twin: no equipment mapping, camera feed or telemetry source is
connected. The existing RTSP installer preview is a separate, one-frame camera check, not a telemetry feed.

The viewer is bundled locally from Three.js 0.187.0 (MIT licence in `web/scripts/twin-viewer/THREE-LICENSE.txt`).
To rebuild after editing its source, run `npm ci --prefix web/scripts/twin-viewer` followed by
`npm run build --prefix web/scripts/twin-viewer`. The CSP permits `data:` and `blob:` connections for embedded local
model resources; the loader rejects external resources instead of fetching them.

### Auto-labelling locally

The web process only queues jobs. To run them, install the model packages and start the worker in a second terminal:

```bash
python -m pip install -r web/requirements-autolabel.txt
python web/manage.py autolabel_worker          # first run downloads SAM + CLIP weights (~1 GB)
```

Then open an image project, add images, and choose **Auto-label unlabeled images**. Set
`ATHENA_AUTOLABEL_BACKEND=disabled` to hide the feature.

### Tests

```bash
python web/manage.py test projects
```

The suite covers sign-in, lockout, CSRF, CSP, deploy-time settings validation, the API, the auto-label queue and
review rules (with a deterministic stand-in for the model), the dataset API (review gating, validation,
splits, immutability, COCO/YOLO round trips), the training lifecycle, the Teach flow's data-health and plain-results endpoints,
the one-click start, the download switch, operating points, the improve loop (correction import and the comparison with the model in use), model decisions, check screens, access roles, and the connector SDK's console sink. The real SAM + CLIP
pipeline is not run in the suite. As reported by the lead's own runs on 2026-10-24 (not re-run by the docs pass), the suite has 1410 tests: OK with 28 skipped in a lean environment (no torch) and with 18 skipped in one that has torch and torchvision; the skips are the tests that need those packages. The
D-FINE backend's 81 tests need `transformers` and `scipy` and run in a separate environment (`web/projects/tests_training_dfine.py`), not in the main suite.

### Browser smoke test (a real browser, one command)

The Django tests read the JavaScript as text, so a script that throws on load leaves every button dead while the
suite stays green (see `docs/blog/2026-10-tests-green-console-dead.md`). The smoke test opens the real pages in a
real browser instead:

```bash
npm install --prefix web/scripts/.smoke playwright          # once; a development tool, not a dependency of the product
npx --prefix web/scripts/.smoke playwright install chromium  # add `webkit` for the Safari engine
bash web/scripts/run_browser_smoke.sh                        # Chromium
bash web/scripts/run_browser_smoke.sh webkit "iPhone 13"     # Safari engine, phone emulation
python web/scripts/run_training_frame_browser.py             # real training-frame flow; also needs ffmpeg and ffprobe
```

`run_browser_smoke.sh` builds a disposable database in a temporary folder (never your data folder), starts the console
on a free loopback port, runs `scripts/browser_smoke.mjs`, then stops the server and deletes everything. Needs Node 18+
and the console's Python requirements (`ATHENA_SMOKE_PYTHON` picks the interpreter; `PLAYWRIGHT_NODE_MODULES` points at
an existing `node_modules` that has `playwright`). It fails (exit 1) on an uncaught script error, a console error, a
Content Security Policy violation, a failed request, a console that rendered but did not start, a control or form
without an accessible name, a form field under 16 px or a page that scrolls sideways at 390/820/1024/1440 px, a
dialog that lets Tab or Shift+Tab leave it or does not return focus, and a created project missing from the address.
It does not measure accuracy, test real operators, Firefox, or a screen reader. CI runs it only on manual dispatch or on
pull requests that change `web/projects/static/**` or `web/projects/templates/**` (job `browser-smoke` in
`.github/workflows/web-ci.yml`).

The disposable seed also exercises populated project, Operations, inspection history and report, upload wizard, AI
settings, Access, Docs, check-screen builder and operator views at 320 and 390 px in both themes. Some other smoke
steps deliberately stub API answers; the runner labels those steps, so they are not evidence of real inference or
training. Narrow-screen checks use browser emulation, not physical devices.

The separate training-frame runner creates a synthetic recording and a disposable database, starts a loopback server,
and verifies extraction, drawing, saving, review, reload and the explicit reviewed-empty path against the real API.
It uses Chromium, the same `ATHENA_SMOKE_PYTHON` and `PLAYWRIGHT_NODE_MODULES` settings, and requires `ffmpeg` and
`ffprobe` on PATH. It removes its temporary data and stops the server even on failure. The
`training-frame-browser` CI job runs this flow on console workflow pushes, pull requests and manual dispatches.

## Implemented

- Sign-in with lockout after repeated failures. Four access roles (Viewer, Labeler, Trainer, Approver) enforced on the server for every write; a role can be given console-wide or for one project (it replaces the console-wide role on that project), but every signed-in person can still see every project. Administrators (superusers) assign roles on the **Access** screen (`/access`), which also shows a record of every role change; `manage.py athena_roles` does the same from the command line; people in no role group count as Labelers (or Viewers with `ATHENA_UNASSIGNED_ROLE=viewer`) and can never approve. Optional rule: whoever started a teaching run cannot approve its model (`ATHENA_APPROVAL_REQUIRES_SECOND_PERSON=1`). See [../docs/guides/access-roles.md](../docs/guides/access-roles.md).
- Create, list, filter, search, and delete project metadata for ten modality types; only image projects have a task workspace.
- A project checklist and short plain-language explanations on each panel (what a project, label, or suggestion is), rather than tool jargon.
- Light and dark console themes (`docs/design/DESIGN.md`). A project opens on its **Overview**: one recommended next step (the first checklist step still to do, with the role it needs) and four counts (pictures, pictures to review, snapshots saved, approved models), above the checklist. It shows one part at a time (Labels, Pictures, Make a training set, Teach the computer, Check screens), with Back / Next / Overview buttons; the picture-marking window fits a 1366×768 screen and keeps Done in view; results of an action appear in a message at the bottom of the window.
- Label editor: add, rename, reorder, and remove a project's labels without code. Renaming a label also renames it on boxes already drawn.
- Import, preview, and delete JPEG/PNG/WebP images (validated, capped at 20 MB / 25 MP per image and 100 MB per batch, SHA-256 recorded).
- Manual bounding boxes: pointer or keyboard creation, class reassignment, move/resize, delete, 50–400% zoom, pan, undo/redo of the last 100 changes while the dialog is open.
- Auto-labelling: SAM proposes regions, CLIP names them with the project's labels. Jobs run per image or per project in a worker, with progress and cancel. Proposals are marked **Needs review** with model name and score, and are accepted, corrected, or rejected one by one or in bulk. A re-run replaces only unreviewed proposals.
- Dataset versions and export, **JSON API plus a "Make a training set" console panel** (save a snapshot, see the per-group counts, download a COCO or YOLO zip; the API has more than the panel shows): `GET …/datasets/readiness` previews what would be exported and what blocks it; `POST …/datasets` freezes an immutable, numbered version containing only accepted boxes (model proposals still marked **Needs review** are excluded and counted), with a deterministic 80/10/10 train/val/test split by image checksum and a `manifest.json` carrying a SHA-256; `GET …/datasets/<id>/export?format=coco|yolo` streams a zip. Geometry, label, and file-checksum problems block a version and are reported per image. See [../docs/guides/data-export.md](../docs/guides/data-export.md).
- Teaching and results (prototype, tested on synthetic data and a toy model only): a "Teach the computer" part with one primary button, a picture check that counts boxes per label and flags near-copies before teaching (`GET …/datasets/health`), a Quick / Better choice, and a plain-language results card ("found X of Y", a verdict that is never called accurate, a list of the pictures it got wrong). It always starts from a ready-made model and refuses to start from nothing unless an administrator chooses to; the ready-made models are off until downloads are allowed (see [DEPLOYMENT.md](DEPLOYMENT.md#ready-made-starting-models-in-the-teach-panel)). The training helper is `manage.py train_worker`; model decisions (move to trial, approve, go back) and check screens (`/projects/<id>/check-screen/setup`, `/check/<slug>`) use the approved model through `manage.py inference_worker`. See [../docs/guides/model-quality.md](../docs/guides/model-quality.md) and [../docs/api-reference.md](../docs/api-reference.md).
- Connectors: `athena_sdk.connectors` (folder drop, HTTP push, a console sink; reference implementations, no real scanner protocol) sends images to a check screen through a service account.
- Improve loop (prototype, synthetic data and stand-in models only): a Labeler pulls check-screen corrections into a project from the "Corrections from check screens" card (`GET`/`POST …/feedback/corrections[/import]`, `web/projects/feedback_import.py`): each picture is copied once, its confirmed or drawn boxes arrive as **Needs review** (a wrongly drawn model box is never copied), an append-only `FeedbackImport` row keeps the lineage, camera-rotated pictures are skipped, and auto-suggest leaves these pictures alone. After teaching, the results card shows a paired comparison with the model in use (`evaluation["comparison"]`, fairness rule, "cannot tell" below 30 test boxes per label). Nothing changes a model by itself. Guide: [../docs/guides/improve-loop.md](../docs/guides/improve-loop.md); shapes: [../docs/api-reference.md](../docs/api-reference.md#console-http-api-the-improve-loop-2026-10-24-prototype).
- `/healthz`, strict CSP, HSTS, secure cookies, Docker packaging.

## Not implemented

Hiding a project from some people (per-project roles limit who may change a project, not who may see it), delegated role assignment (only superusers assign), export of the role-change record, encryption at rest, rights evidence/review, a snapshot that is blocked by near-duplicate (not just byte-identical) leaks (a read-only
warning exists, tried only on generated pictures), re-importing an exported dataset, a real-operator trace of the correction-to-new-model path (the pieces exist, see Implemented), any measured
accuracy of a trained model on real scanner pictures (the only numbers are on synthetic shapes), real scanner or industrial-feed
connectors, modality plugins, and any benchmark of auto-label accuracy. A real run on the one-click path with real ready-made
weights, a real usability session with operators, Firefox and Safari testing of the Teach flow, and a screen-reader pass have not been
done. Undo/redo is in memory only; full assistive-technology verification has not been done. A dataset version reflects only which
boxes a person accepted; it says nothing about whether you have the rights to use the images, and nothing in the training step
gates on that.
