# Changelog

All notable changes to the **Athena OS landing** branch and the product releases it surfaces.

The format is based on Keep a Changelog. Product version source of truth on `main` is `RELEASE_VERSION` in `web/athena_web/settings.py`.

## [Landing 2026-12-03] — interest, console realism, v1.12.1

### Added

- Open-source **interest registration** form (`#interest`) with local ledger, optional FormSubmit/Formspree endpoint, copy note, and export.
- **Console shell** window chrome around the hero synthetic demo and the real-screenshot gallery (version chip, localhost bar).
- **Console gallery** with real 1440×900 smoke-seed screenshots (Home, New inspection, Custom detectors, Operator check). Gallery chrome is window bar + tabs only — screenshots already include the real sidebar.
- On-page **Latest development** section driven by `site.changelog`.
- Release **v1.12.1** in nav, hero, console chrome, footer, meta, and JSON-LD `softwareVersion`.

### Changed

- Primary CTAs point to interest / console / docs instead of implying a live app or GitHub “get the code” path.
- Hero demo label is **Synthetic example** (not “live”).
- FAQ includes how to register interest and states current release 1.12.1.
- **Denser layout:** tighter hero/section/final padding, shorter hero copy, 16:10 demo frame, two-column hero kept until 900px, marketing chrome never draws a decorative sidebar (avoids empty side rails and nested dashboards).
- **Operator detection HUD** on the hero demo: FRAME CHECK strip, corner brackets, one-shot scan, confidence chips on boxes, and honesty footer (“synthetic seed · not continuous live · person decides”).

### Fixed

- Landing README no longer claims primary CTAs go to the GitHub repository (SEO gate forbids that in `dist/`).
- Console gallery no longer nests a fake sidebar around full console screenshots (dashboard-inside-dashboard).
- Hero no longer leaves a tall empty industrial band beside a short copy column.

## Product releases mirrored on the page

### [1.12.1] — 2026-12-03

- Preserve presentation frames when packet durations overlap.
- Ignore stale training-frame review responses.

### [1.12.0] — 2026-12-02

- Local digital twin preview (illustrative scene + browser GLB/glTF viewer).
- Theme-aware training-frame fixes; models not persisted; no connected telemetry.

### [1.11.3] — 2026-12-01

- Landing primary-button / selected-example contrast.
- Audio training export corrections.
