import { useState } from "react";
import homeShot from "./assets/console/01-home-desktop.png";
import detectorsShot from "./assets/console/02-detectors-desktop.png";
import inspectShot from "./assets/console/05-inspect-new-desktop.png";
import operatorShot from "./assets/console/06-check-operator-desktop.png";
import site from "./content/site.json";

const SHOTS = [
  {
    id: "home",
    label: "Home",
    caption: "Inspect home — ask in plain words or start a ready-made check",
    src: homeShot,
    alt: "Athena OS console home with left sidebar, ask box, and ready-made inspections",
  },
  {
    id: "inspect",
    label: "New inspection",
    caption: "Drop photos and optional mark-areas — still frames, not live monitoring",
    src: inspectShot,
    alt: "Athena OS new inspection screen with photo drop zone and mark-areas tools",
  },
  {
    id: "detectors",
    label: "Custom detectors",
    caption: "Build → Custom detectors — projects, overview counts, human-gated teach loop",
    src: detectorsShot,
    alt: "Athena OS custom detectors project list and overview",
  },
  {
    id: "operator",
    label: "Operator check",
    caption: "Operator check + detection HUD — boxes and confidence on this picture; person decides (not continuous live)",
    src: operatorShot,
    alt: "Athena OS operator check screen with detection boxes, confidence chips, and human review gate",
  },
];

const NAV = [
  { group: "Inspect", items: ["Home", "Inspections"] },
  { group: "Build", items: ["Custom detectors", "People counting"] },
  { group: "Settings", items: ["AI model", "Access"] },
  { group: "Learn", items: ["Docs wiki"] },
];

export function ConsoleShell({ children, mode = "live", activeShot = "home", onSelectShot }) {
  const shot = SHOTS.find((s) => s.id === activeShot) || SHOTS[0];
  // Never draw a decorative sidebar on the marketing page: live demo content is
  // synthetic, and gallery shots already include the real console rail. Chrome +
  // content only keeps the hero dense and avoids empty side columns.
  const showPreviewSidebar = false;

  return (
    <div className="lp-console" data-testid="landing-console-shell" data-mode={mode}>
      <div className="lp-console-chrome">
        <div className="lp-console-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </div>
        <div className="lp-console-url">
          <span>localhost:8000</span>
          <code>Athena OS · v{site.releaseVersion}</code>
        </div>
        <span className="lp-console-badge">Desktop web · synthetic smoke seed</span>
      </div>

      <div className="lp-console-body" data-has-side={showPreviewSidebar ? "true" : "false"}>
        {showPreviewSidebar ? (
          <aside className="lp-console-side" aria-label="Console navigation preview">
            <div className="lp-console-brand">
              <span className="lp-console-mark" />
              <span>
                Athena<em>OS</em>
              </span>
            </div>
            <div className="lp-console-cta" aria-hidden="true">
              New inspection
            </div>
            <nav className="lp-console-nav">
              {NAV.map((block) => (
                <div key={block.group}>
                  <p>{block.group}</p>
                  <ul>
                    {block.items.map((item) => (
                      <li key={item} data-active={item === "Home" ? "true" : "false"}>
                        {item}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </nav>
            <div className="lp-console-side-foot">
              <span className="lp-console-user" aria-hidden="true">
                A
              </span>
              <span>operator</span>
              <small data-testid="landing-console-version">Athena OS {site.releaseVersion}</small>
            </div>
          </aside>
        ) : null}

        <div className="lp-console-main">
          {mode === "shots" ? (
            <>
              <div className="lp-console-shot-tabs" role="tablist" aria-label="Real console screens">
                {SHOTS.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    role="tab"
                    aria-selected={shot.id === s.id}
                    className="lp-console-shot-tab"
                    data-testid={`landing-console-shot-${s.id}`}
                    onClick={() => onSelectShot?.(s.id)}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
              <figure className="lp-console-shot">
                <img src={shot.src} alt={shot.alt} width={1440} height={900} loading="lazy" />
                <figcaption>
                  <strong>{shot.caption}</strong>
                  <span>1440×900 Chromium capture · synthetic data · full console shell already in the image · not a live deployment</span>
                </figcaption>
              </figure>
            </>
          ) : (
            <div className="lp-console-live">{children}</div>
          )}
        </div>
      </div>
    </div>
  );
}

export function ConsoleGallery() {
  const [active, setActive] = useState("home");

  return (
    <section
      className="lp-section lp-console-gallery"
      id="console"
      aria-labelledby="console-title"
      data-testid="landing-console-gallery"
    >
      <div className="lp-container">
        <div className="lp-head lp-head--split lp-reveal">
          <div>
            <h2 className="lp-h2" id="console-title">
              The real console interface.
            </h2>
          </div>
          <p className="lp-sub">
            Same shell operators use on <code>main</code> today: fixed left sidebar, light canvas, one accent.
            Screenshots are full desktop web views of a disposable smoke seed — the chrome is already in the image,
            so this gallery does not draw a second sidebar around them.
          </p>
        </div>
        <div className="lp-reveal">
          <ConsoleShell mode="shots" activeShot={active} onSelectShot={setActive} />
        </div>
      </div>
    </section>
  );
}
