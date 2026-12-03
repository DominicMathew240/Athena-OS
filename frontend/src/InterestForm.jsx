import { useEffect, useId, useState } from "react";
import { Icon } from "./icons.jsx";
import site from "./content/site.json";

const STORAGE_KEY = "athena-os-interest-v1";
const interest = site.interest || {};

function readLocalLedger() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

function writeLocalLedger(list) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
  } catch {
    /* private mode or quota — still show success for this session */
  }
}

function isValidEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value || "").trim());
}

function buildNote(payload) {
  return [
    `Athena OS open-source interest · v${site.releaseVersion}`,
    `Name: ${payload.name}`,
    `Email: ${payload.email}`,
    `Role: ${payload.role}`,
    `Use case: ${payload.useCase}`,
    payload.note ? `Note: ${payload.note}` : null,
    `Recorded: ${payload.at}`,
    `Source: ${site.siteUrl}`,
  ]
    .filter(Boolean)
    .join("\n");
}

export function InterestForm() {
  const formId = useId();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState(interest.roles?.[0] || "");
  const [useCase, setUseCase] = useState(interest.useCases?.[0] || "");
  const [note, setNote] = useState("");
  const [consent, setConsent] = useState(false);
  const [status, setStatus] = useState("idle");
  const [error, setError] = useState("");
  const [localCount, setLocalCount] = useState(0);
  const [lastNote, setLastNote] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setLocalCount(readLocalLedger().length);
  }, []);

  async function onSubmit(ev) {
    ev.preventDefault();
    setError("");
    setCopied(false);

    const payload = {
      name: name.trim(),
      email: email.trim(),
      role,
      useCase,
      note: note.trim(),
      consent: true,
      releaseVersion: site.releaseVersion,
      at: new Date().toISOString(),
      source: "landing-interest",
    };

    if (!payload.name) {
      setError("Add your name so we know who to count.");
      return;
    }
    if (!isValidEmail(payload.email)) {
      setError("Enter a real email address we can reply to if needed.");
      return;
    }
    if (!consent) {
      setError("Tick the box to confirm we may record your interest.");
      return;
    }

    setStatus("submitting");
    const endpoint = String(interest.endpoint || "").trim();

    try {
      if (endpoint) {
        const res = await fetch(endpoint, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            ...payload,
            _subject: `Athena OS interest · ${payload.role} · v${site.releaseVersion}`,
            _template: "table",
          }),
        });
        if (!res.ok) {
          throw new Error(`Remote submit failed (${res.status})`);
        }
      }

      const ledger = readLocalLedger();
      const deduped = ledger.filter((row) => row.email?.toLowerCase() !== payload.email.toLowerCase());
      deduped.push(payload);
      writeLocalLedger(deduped);
      setLocalCount(deduped.length);
      setLastNote(buildNote(payload));
      setStatus(endpoint ? "remote" : "local");
      setName("");
      setEmail("");
      setNote("");
      setConsent(false);
    } catch (err) {
      const ledger = readLocalLedger();
      const deduped = ledger.filter((row) => row.email?.toLowerCase() !== payload.email.toLowerCase());
      deduped.push(payload);
      writeLocalLedger(deduped);
      setLocalCount(deduped.length);
      setLastNote(buildNote(payload));
      setStatus("local");
      setError(
        endpoint
          ? "The remote interest service did not accept the form. Your details were saved in this browser so you can copy them below."
          : "",
      );
    }
  }

  async function copyNote() {
    if (!lastNote) return;
    try {
      await navigator.clipboard.writeText(lastNote);
      setCopied(true);
    } catch {
      setCopied(false);
      setError("Could not copy automatically — select the note text and copy it yourself.");
    }
  }

  function downloadLedger() {
    const ledger = readLocalLedger();
    const blob = new Blob([JSON.stringify(ledger, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `athena-os-interest-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const done = status === "remote" || status === "local";

  return (
    <section className="lp-section lp-interest" id="interest" aria-labelledby="interest-title" data-testid="landing-interest">
      <div className="lp-container">
        <div className="lp-interest-grid lp-reveal">
          <div className="lp-interest-copy">
            <p className="lp-version-pill" data-testid="landing-release-version">
              Current release <strong>v{site.releaseVersion}</strong>
            </p>
            <h2 className="lp-h2" id="interest-title">
              {interest.heading || "Register interest"}
            </h2>
            <p className="lp-sub">{interest.lead}</p>
            <ul className="lp-interest-points">
              <li>
                <Icon name="check" size={16} />
                Counts real people who want the open-source toolkit
              </li>
              <li>
                <Icon name="check" size={16} />
                No sign-in, no install, no cloud bill
              </li>
              <li>
                <Icon name="check" size={16} />
                Product on <code>main</code> is at v{site.releaseVersion}
              </li>
            </ul>
            <p className="lp-interest-privacy">{interest.privacy}</p>
            {localCount > 0 && (
              <p className="lp-interest-localcount" data-testid="landing-interest-local-count">
                <strong>{localCount}</strong> interest {localCount === 1 ? "record" : "records"} saved in this browser
                {interest.endpoint ? " (also sent to the project inbox when the form service accepts it)." : "."}
              </p>
            )}
          </div>

          <div className="lp-interest-card">
            {done ? (
              <div className="lp-interest-success" role="status" data-testid="landing-interest-success">
                <span className="lp-interest-success-mark" aria-hidden="true">
                  <Icon name="check" size={22} />
                </span>
                <h3>{status === "remote" ? "Interest recorded." : "Interest saved on this device."}</h3>
                <p>
                  {status === "remote"
                    ? "Thanks — you are on the open-source interest list."
                    : "This marketing site has no server of its own. Your details stay in this browser until a form endpoint is configured. Copy the note below if you want to send it yourself."}
                </p>
                {lastNote && (
                  <pre className="lp-interest-note" tabIndex={0}>
                    {lastNote}
                  </pre>
                )}
                <div className="lp-cta-row">
                  <button type="button" className="lp-btn lp-btn--primary" onClick={copyNote} data-testid="landing-interest-copy">
                    {copied ? "Copied" : "Copy interest note"}
                    <Icon name="arrow" size={16} />
                  </button>
                  <button type="button" className="lp-btn lp-btn--outline" onClick={() => setStatus("idle")} data-testid="landing-interest-another">
                    Register another person
                  </button>
                </div>
                {error && <p className="lp-interest-error">{error}</p>}
              </div>
            ) : (
              <form className="lp-interest-form" onSubmit={onSubmit} noValidate data-testid="landing-interest-form">
                <div className="lp-interest-fields">
                  <label className="lp-field" htmlFor={`${formId}-name`}>
                    <span>Name</span>
                    <input
                      id={`${formId}-name`}
                      name="name"
                      type="text"
                      autoComplete="name"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Alex Rahman"
                      data-testid="landing-interest-name"
                    />
                  </label>
                  <label className="lp-field" htmlFor={`${formId}-email`}>
                    <span>Work email</span>
                    <input
                      id={`${formId}-email`}
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@company.com"
                      data-testid="landing-interest-email"
                    />
                  </label>
                  <label className="lp-field" htmlFor={`${formId}-role`}>
                    <span>Your role</span>
                    <select
                      id={`${formId}-role`}
                      name="role"
                      value={role}
                      onChange={(e) => setRole(e.target.value)}
                      data-testid="landing-interest-role"
                    >
                      {(interest.roles || []).map((item) => (
                        <option key={item} value={item}>
                          {item}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="lp-field" htmlFor={`${formId}-use`}>
                    <span>What interests you most?</span>
                    <select
                      id={`${formId}-use`}
                      name="useCase"
                      value={useCase}
                      onChange={(e) => setUseCase(e.target.value)}
                      data-testid="landing-interest-use"
                    >
                      {(interest.useCases || []).map((item) => (
                        <option key={item} value={item}>
                          {item}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="lp-field lp-field--full" htmlFor={`${formId}-note`}>
                    <span>Optional note</span>
                    <textarea
                      id={`${formId}-note`}
                      name="note"
                      rows={3}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Site type, data you already have, or what would make you try it first…"
                      data-testid="landing-interest-note"
                    />
                  </label>
                </div>

                <label className="lp-consent" htmlFor={`${formId}-consent`}>
                  <input
                    id={`${formId}-consent`}
                    name="consent"
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                    data-testid="landing-interest-consent"
                  />
                  <span>I want to be counted as interested in Athena OS open source. You may store these details for that purpose.</span>
                </label>

                {error && (
                  <p className="lp-interest-error" role="alert" data-testid="landing-interest-error">
                    {error}
                  </p>
                )}

                <div className="lp-interest-actions">
                  <button
                    type="submit"
                    className="lp-btn lp-btn--primary lp-btn--lg"
                    disabled={status === "submitting"}
                    data-testid="landing-interest-submit"
                  >
                    {status === "submitting" ? "Sending…" : "Count me in"}
                    <Icon name="arrow" size={18} />
                  </button>
                  {localCount > 0 && (
                    <button type="button" className="lp-btn lp-btn--line" onClick={downloadLedger} data-testid="landing-interest-export">
                      Export local interest list
                    </button>
                  )}
                </div>
              </form>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
