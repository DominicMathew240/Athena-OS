# Athena OS landing page

Static React (Vite) marketing site for Athena OS. **No backend, no sign-in, no API on this host.**

This branch is only the public page. The product source and console live on `main` (current release **1.12.1**).

Live URL: https://dominicmathew240.github.io/Athena-OS/

## What this page does

- Shows the open-source product story with a **realistic console shell** (sidebar + stage) and real desktop screenshots from a disposable smoke seed.
- Surfaces **release v1.12.1** in the nav, hero, console chrome, changelog, footer, and JSON-LD.
- Collects **open-source interest** via the Register interest form (`#interest`) so maintainers can count who wants the project.
- Keeps primary CTAs on-page (interest / console / docs). Portfolio and Inspec-Ther links stay external. The SEO gate forbids shipping the GitHub profile/repo URL or login CTAs in `dist/`.

## Interest form (counting users)

The form stores a local ledger in the browser and can also POST to a remote endpoint when configured.

1. Open `frontend/src/content/site.json`.
2. Set `interest.endpoint` to a FormSubmit or Formspree AJAX URL, for example:
   - `https://formsubmit.co/ajax/you@example.com`
   - `https://formspree.io/f/xxxxxx`
3. Rebuild and deploy. First FormSubmit delivery usually needs one confirmation click in that inbox.
4. Until an endpoint is set, each submit still saves on-device and offers **Copy interest note** / **Export local interest list** so nothing is silently lost.

Do not put secrets in the repo. The endpoint is a public form URL only.

## Local

```bash
npm install
npm run dev
```

## Build & checks

```bash
npm run build
npm test
npm run preview
```

`npm test` runs advisory + JSON-LD + production build + SEO checks (including release version and interest surface).

Output is `frontend/dist/` (also linked as root `dist/` by the root package scripts). GitHub Pages deploys that folder from this branch.

## Changelog

See [CHANGELOG.md](./CHANGELOG.md) for landing-page history and the product releases mirrored on the page (1.12.1, 1.12.0, 1.11.3).

## Licence

Apache-2.0 for the code. Fonts are SIL OFL 1.1 (`frontend/src/assets/fonts/OFL-*.txt`). Model weights are not shipped. Console screenshots under `frontend/src/assets/console/` are synthetic smoke-seed captures for illustration only.

## Deploy

The Vite app lives in `frontend/` (a `package.json` is also at the repo root so hosts that look either place can build).

- Build command: `npm run build`
- Publish directory: `dist`
- Node: 22+
- Root / base directory: leave empty (or set it to `frontend` and publish `dist`)
