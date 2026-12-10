import { useState } from "react";
import site from "./content/site.json";

export function ChangelogSection() {
  const entries = site.changelog || [];
  const [open, setOpen] = useState(entries[0]?.version || "");
  const currentVersion = site.releaseVersion;

  return (
    <section className="lp-section lp-changelog" id="changelog" aria-labelledby="changelog-title" data-testid="landing-changelog">
      <div className="lp-container">
        <div className="lp-head lp-head--split lp-reveal">
          <div>
            <p className="lp-eyebrow">Release notes</p>
            <h2 className="lp-h2" id="changelog-title">
              Latest development
            </h2>
          </div>
          <p className="lp-sub">
            Product release <strong>v{site.releaseVersion}</strong> on <code>main</code>. Entries below match
            shipped console work only — not a roadmap.
          </p>
        </div>
        <div className="lp-changelog-list lp-reveal" role="list">
          {entries.map((entry, index) => {
            const isOpen = open === entry.version;
            const isCurrent = entry.version === currentVersion;
            return (
              <article
                key={entry.version}
                className="lp-changelog-item"
                data-open={isOpen}
                data-current={isCurrent || undefined}
                role="listitem"
              >
                <button
                  type="button"
                  className="lp-changelog-head"
                  aria-expanded={isOpen}
                  onClick={() => setOpen(isOpen ? "" : entry.version)}
                  data-testid={`landing-changelog-${entry.version}`}
                >
                  <span className="lp-changelog-ver">
                    v{entry.version}
                    {isCurrent ? <em className="lp-changelog-badge">Current</em> : null}
                    {index === 0 && !isCurrent ? <em className="lp-changelog-badge">Latest</em> : null}
                  </span>
                  <span className="lp-changelog-title">{entry.title}</span>
                  <time className="lp-changelog-date" dateTime={entry.date}>
                    {entry.date}
                  </time>
                  <span className="lp-changelog-chevron" aria-hidden="true" data-open={isOpen}>
                    <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
                      <path d="M3.5 5.25 7 8.75l3.5-3.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </span>
                </button>
                {isOpen && (
                  <ul className="lp-changelog-body">
                    {(entry.items || []).map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                )}
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}
