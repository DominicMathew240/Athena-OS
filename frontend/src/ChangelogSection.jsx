import { useState } from "react";
import site from "./content/site.json";

export function ChangelogSection() {
  const entries = site.changelog || [];
  const [open, setOpen] = useState(entries[0]?.version || "");

  return (
    <section className="lp-section lp-changelog" id="changelog" aria-labelledby="changelog-title" data-testid="landing-changelog">
      <div className="lp-container">
        <div className="lp-head lp-head--split lp-reveal">
          <div>
            <h2 className="lp-h2" id="changelog-title">
              Latest development.
            </h2>
          </div>
          <p className="lp-sub">
            Product release <strong>v{site.releaseVersion}</strong> on <code>main</code>. Entries below match the
            shipped console — not planned work.
          </p>
        </div>
        <div className="lp-changelog-list lp-reveal">
          {entries.map((entry) => {
            const isOpen = open === entry.version;
            return (
              <article key={entry.version} className="lp-changelog-item" data-open={isOpen}>
                <button
                  type="button"
                  className="lp-changelog-head"
                  aria-expanded={isOpen}
                  onClick={() => setOpen(isOpen ? "" : entry.version)}
                  data-testid={`landing-changelog-${entry.version}`}
                >
                  <span className="lp-changelog-ver">v{entry.version}</span>
                  <span className="lp-changelog-title">{entry.title}</span>
                  <span className="lp-changelog-date">{entry.date}</span>
                </button>
                {isOpen && (
                  <ul>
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
