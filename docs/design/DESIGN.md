# Athena console: design contract

This describes the current console design. Screenshots used for prototype verification contain synthetic data. The console supports
both a light, clean workspace and a dark control-room theme. The implementation in `web/projects/static/projects/tokens.css` is the
source of truth for colour, typography, radius and shadow tokens; individual legacy screens may map older names onto these tokens.

Reference for workflow and progressive disclosure: Roboflow's project-based flow (images, labels, annotation, dataset versions,
models, deployment). Athena keeps its own words, colours and review rules. Nothing here implies Athena has Roboflow's feature set.

## The rules

### UI change guardrails

The existing Athena console is the approved visual baseline. Feature work must preserve its page shell, navigation,
typography, layout conventions, and both light and dark themes. A standalone concept image is not approval to redesign
the product. Do not replace the site's visual identity, reorganize unrelated screens, or introduce a new global palette,
font, sidebar, or component style without the owner's explicit approval.

- **Do:** extend the existing shell; use shared semantic tokens and components; keep changes local to the feature;
  retain existing interactions and accessibility; verify populated, empty, error and narrow-screen states where relevant.
- **Do not:** present sample or simulated telemetry as live, imply an unavailable capability works, hide unknown or stale
  source state, or silently replace a working workflow with a visual mockup.
- **Before editing:** inspect the current template, styles, token definitions and relevant behaviour; compare against the
  existing screen rather than a separate prototype. Note unrelated uncommitted changes and leave them intact.
- **Before merging:** exercise the real page in both themes at phone and desktop widths, check for overflow and usable
  controls, and identify any intentional visual changes and unverified states in the handoff. Synthetic browser data must
  remain clearly distinguished from real deployments; visual checks do not by themselves prove accessibility or live data.

1. **A quiet, theme-aware page.** Use `--c-bg`, `--c-surface` and the line and shadow tokens rather than fixed light colours.
   The navigation rail remains dark in both themes. Use token-based depth where the implementation calls for it.
2. **One action colour.** The theme's `--c-accent` and `--c-on-accent` pair marks the main
   action, the focus ring, and "this is where you are" (current tab, current row, the next step). A part of the page has one
   primary button wherever possible; secondary controls use theme-aware surfaces and borders.
3. **Colour carries meaning only.** Green = done or ready, red = a problem or something that deletes, amber = read this first (a
   limit, a warning, a suggestion that still needs a person). A status is always also a word or a mark (a ring, a dashed edge, a
   tick), never a colour alone.
4. **Purposeful type.** The shared tokens define Anybody for display, Hanken Grotesk for body and Martian Mono for code and
   technical details. Use the type role chosen by the component; legacy screens may still use the body face for headings.
5. **Hairlines inside a panel.** Borders and spacing separate sections; reserve nested cards for things a person acts on.
6. **Visible focus.** Preserve a clearly visible keyboard focus indicator against both light and dark surfaces.
7. **Use semantic theme tokens** for surfaces, text, borders and controls. Image annotation overlays may need fixed colours for
   visibility over photographs; validate them against the image as well as both surrounding themes.

## Tokens and themes

| Role | Light | Dark |
|---|---|---|
| Page `--c-bg` | `#f3f5f8` | `#080c12` |
| Surface `--c-surface` | `#ffffff` | `#0f151e` |
| Text `--c-text` | `#0c1423` | `#edf2f7` |
| Accent `--c-accent` | `#0369a1` | `#38bdf8` |
| Accent text `--c-on-accent` | `#ffffff` | `#04121c` |
| Image stage `--c-stage` | `#0a0f17` | `#04070b` |

`--c-surface-2`, `--c-surface-3`, line, status, shadow and radius tokens are defined alongside these values in `tokens.css`.
`theme.js` applies the saved `athena-theme` before first paint; light is the fallback. Check actual component contrast in both
themes rather than assuming every token combination passes.

## Components

- **Button**: accent fill = the main action; a theme-aware surface and edge = secondary actions; danger styling identifies
  destructive actions. Selected filters and tabs use the theme's accent treatment.
- **Panel** `.panel`; **note** (amber tint and edge: `.gate-note`, `.dataset-note`, `.train-ack`, `.result-limits`); **problem**
  (red tint and edge: `.form-error`, `.dataset-problems`); **done** (green tint and edge).
- **Overview** (new, `#overview`): at the top of an image project, one `.next-step` card with the first step that is still to do
  (read from the same list as the checklist underneath, never computed separately) and one blue button, then a four-count strip
  (`.project-counts`: pictures, pictures to review, snapshots saved, approved models). A person without the needed role sees the
  same sentence the server would refuse with, and the button is switched off. The counts are fields of the project list API
  (`image_count`, `pending_pictures` (added with this redesign: pictures with at least one box still waiting), `dataset_count`,
  `approved_model_count`); nothing is estimated in the browser.
- **Table**: themed head row, hairlines between rows, accent treatment for the current row.
- **Dialog**: theme-aware surface, a head with a hairline, one primary action and a translucent backdrop.
- **Project tabs** (`.jump`): quiet text tabs, with an accent treatment for the current one. Names are the existing plain-language ones (Overview,
  Labels, Pictures, Make a training set, Teach the computer, Check screens).
- **Brand**: the Athena mark (`brand/athena-mark-96.png`) and the name "Athena" in the body face.
- Error pages (403, 404, 500) and the "you may not open this" page share `templates/projects/message.html`.

## Decisions (mine, to be confirmed by the owner)

- **Both themes are implemented.** `:root[data-theme="dark"]` overrides the shared semantic tokens; the dark navigation rail
  is retained in both themes.
- **Names kept, not renamed to the plan's nouns.** The plan proposes Images / Dataset versions / Models. The console's own words
  (Pictures, snapshot, Teach the computer) were tried with a simulated non-technical user (`docs/dogfood/`) and many tests pin
  them. The mapping to the plan's areas is in `docs/design/journey-map.md`. Renaming is a copy decision, not a styling one.
- **The project list and the open project still share one page.** Splitting them into two routes is the larger structural step
  in the plan (Epic C); it is not done here.
- **Fonts are self-hosted.** The current token file loads Anybody, Hanken Grotesk and Martian Mono.
- **Check-screen box colours do not follow the page.** Yellow (found by the computer), teal (added by a person) and red-orange
  (the one being looked at) stay fixed so they read on any photograph.

## Checked

See `docs/dogfood/2026-10-30-light-theme-redesign.md` for what was measured (Chromium, synthetic data) and what was not.
