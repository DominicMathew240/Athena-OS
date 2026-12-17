/* Human Review Queue UI (D01, D02). */
(() => {
  "use strict";
  const { api, esc } = window.AthenaApp;
  let activeFilter = "open";

  const listEl = document.getElementById("rq-list");
  const errorEl = document.getElementById("rq-error");

  function showError(msg) {
    if (!errorEl) return;
    errorEl.textContent = msg || "";
    errorEl.hidden = !msg;
  }

  async function loadQueue() {
    showError("");
    try {
      const data = await api(`/api/review-queue?status=${encodeURIComponent(activeFilter)}`);
      const counts = data.counts || {};
      const openCount = Number(counts.pending || 0) + Number(counts.claimed || 0);
      const cOpen = document.getElementById("rq-count-open");
      const cRetake = document.getElementById("rq-count-retake");
      const cResolved = document.getElementById("rq-count-resolved");
      if (cOpen) cOpen.textContent = String(openCount);
      if (cRetake) cRetake.textContent = String(counts.retake_requested || 0);
      if (cResolved) cResolved.textContent = String(counts.resolved || 0);

      const cases = data.cases || [];
      if (!cases.length) {
        listEl.innerHTML = `<div class="cw-card"><p class="a-help">No cases in this view right now.</p></div>`;
        return;
      }

      listEl.innerHTML = cases.map(c => `
        <article class="cw-card" data-case-id="${esc(c.id)}" data-testid="rq-case-${esc(c.id)}">
          <div class="cw-card-head">
            <div>
              <span class="cw-status-pill" data-tone="${c.recommendation === "no_issue_flagged" ? "clear" : c.recommendation === "two_concerns_flagged" ? "concern" : "review"}">${esc(c.recommendation_label)}</span>
              <span class="cw-status-pill">${esc(c.review_status)}</span>
              <h2 class="a-h3" style="margin-top:6px;">${esc(c.workflow_name)} · v${c.workflow_version_number}</h2>
              <p class="a-help">${esc(c.summary_text)}</p>
            </div>
            ${c.image_url ? `<img src="${esc(c.image_url)}" alt="Package photo" style="width:120px;height:86px;object-fit:cover;border-radius:8px;">` : ""}
          </div>

          <div class="cw-grid-2">
            ${(c.steps || []).map(s => `
              <div class="cw-card" style="padding:12px;">
                <strong>${esc(s.title)}</strong>
                <span class="a-help">${esc(s.status)} · ${esc(s.outcome)} — ${esc(s.reason_text)}</span>
                <div class="cw-toolbar">
                  <button type="button" class="a-btn" data-rq-fb="${esc(c.workflow_id)}|${esc(c.id)}|${esc(s.slot_key)}|correct">Correct</button>
                  <button type="button" class="a-btn" data-rq-fb="${esc(c.workflow_id)}|${esc(c.id)}|${esc(s.slot_key)}|false_alarm">False alarm</button>
                  <button type="button" class="a-btn" data-rq-fb="${esc(c.workflow_id)}|${esc(c.id)}|${esc(s.slot_key)}|missed_item">Missed item</button>
                </div>
              </div>
            `).join("")}
          </div>

          <div class="cw-field">
            <label for="rq-note-${esc(c.id)}">Review reason / note</label>
            <input type="text" id="rq-note-${esc(c.id)}" placeholder="Reason (required for override, retake, or reopen)">
          </div>

          <div class="cw-toolbar">
            ${c.review_status === "pending" ? `<button type="button" class="a-btn" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|claim|${c.review_revision}|">Claim</button>` : ""}
            ${c.review_status !== "resolved" ? `
              <button type="button" class="a-btn a-btn--primary" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|confirm|${c.review_revision}|confirmed">Confirm</button>
              <button type="button" class="a-btn" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|override|${c.review_revision}|overridden_clear">Override: Clear</button>
              <button type="button" class="a-btn" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|override|${c.review_revision}|overridden_hold">Override: Hold</button>
              <button type="button" class="a-btn" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|retake|${c.review_revision}|">Request retake</button>
            ` : `
              <button type="button" class="a-btn" data-rq-act="${esc(c.workflow_id)}|${esc(c.id)}|reopen|${c.review_revision}|">Reopen</button>
            `}
          </div>

          ${(c.reviews && c.reviews.length) ? `
            <details>
              <summary style="cursor:pointer;font-size:0.86rem;font-weight:600;">Review history (${c.reviews.length})</summary>
              <ul class="cw-history" style="margin-top:8px;">
                ${c.reviews.map(r => `<li><strong>${esc(r.action)}</strong> ${r.outcome ? `(${esc(r.outcome)})` : ""} — ${esc(r.note || "No note")} <small>${esc(r.created_at)}</small></li>`).join("")}
              </ul>
            </details>
          ` : ""}
        </article>
      `).join("");

      listEl.querySelectorAll("[data-rq-act]").forEach(btn => {
        btn.addEventListener("click", async () => {
          const [wfId, caseId, action, rev, outcome] = btn.dataset.rqAct.split("|");
          const note = document.getElementById(`rq-note-${caseId}`)?.value || "";
          showError("");
          try {
            await api(`/api/workflows/${encodeURIComponent(wfId)}/cases/${encodeURIComponent(caseId)}/review`, {
              method: "POST",
              body: JSON.stringify({ action, outcome, note, review_revision: Number(rev) })
            });
            await loadQueue();
          } catch (err) {
            showError(err.message || "Review action failed.");
          }
        });
      });

      listEl.querySelectorAll("[data-rq-fb]").forEach(btn => {
        btn.addEventListener("click", async () => {
          const [wfId, caseId, slotKey, verdict] = btn.dataset.rqFb.split("|");
          const note = document.getElementById(`rq-note-${caseId}`)?.value || "";
          showError("");
          try {
            await api(`/api/workflows/${encodeURIComponent(wfId)}/cases/${encodeURIComponent(caseId)}/feedback`, {
              method: "POST",
              body: JSON.stringify({ slot_key: slotKey, verdict, note })
            });
            await loadQueue();
          } catch (err) {
            showError(err.message || "Tool feedback failed.");
          }
        });
      });
    } catch (err) {
      showError(err.message || "Could not load review queue.");
    }
  }

  document.querySelectorAll("[data-rq-filter]").forEach(btn => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.rqFilter;
      document.querySelectorAll("[data-rq-filter]").forEach(b => b.classList.toggle("a-btn--primary", b === btn));
      loadQueue();
    });
  });

  loadQueue();
})();
