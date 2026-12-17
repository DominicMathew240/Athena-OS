/* Combined Operator Check Screen (C07, D01, D02). */
(() => {
  "use strict";
  const { api, esc } = window.AthenaApp;
  const boot = JSON.parse(document.getElementById("wf-op-bootstrap")?.textContent || "{}");
  let currentCase = null;
  const visibleOverlays = new Set();

  const errorEl = document.getElementById("wf-op-error");
  const resultEl = document.getElementById("wf-op-result");

  function showError(msg) {
    if (!errorEl) return;
    errorEl.textContent = msg || "";
    errorEl.hidden = !msg;
  }

  function renderOverlays() {
    const svg = document.getElementById("wf-op-svg");
    if (!svg || !currentCase) return;
    const colors = ["#ef4444", "#2563eb"];
    const rects = [];
    (currentCase.steps || []).forEach((step, idx) => {
      if (!visibleOverlays.has(step.slot_key)) return;
      const stroke = colors[idx % colors.length];
      (step.predictions || []).forEach(p => {
        const b = p.box || {};
        const x = Number(b.x || 0) * 100;
        const y = Number(b.y || 0) * 100;
        const w = Number(b.width || 0) * 100;
        const h = Number(b.height || 0) * 100;
        rects.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="${stroke}" stroke-width="0.9"></rect>`);
      });
    });
    svg.innerHTML = rects.join("");
  }

  function renderCase(c) {
    currentCase = c;
    if (!resultEl) return;
    resultEl.hidden = false;

    const banner = document.getElementById("wf-op-banner");
    if (banner) {
      banner.dataset.rec = c.recommendation;
      banner.innerHTML = `
        <strong>${esc(c.recommendation_label)}</strong>
        <p style="margin:6px 0 0;">${esc(c.summary_text)}</p>
      `;
    }

    const wrap = document.getElementById("wf-op-canvas-wrap");
    const img = document.getElementById("wf-op-img");
    if (c.image_url && wrap && img) {
      img.src = c.image_url;
      wrap.hidden = false;
    }

    const toggles = document.getElementById("wf-op-overlay-toggles");
    if (toggles) {
      (c.steps || []).forEach(s => { if (visibleOverlays.size < 2) visibleOverlays.add(s.slot_key); });
      toggles.innerHTML = (c.steps || []).map(s => `
        <label style="display:inline-flex;align-items:center;gap:6px;font-size:0.88rem;">
          <input type="checkbox" data-overlay-toggle="${esc(s.slot_key)}" ${visibleOverlays.has(s.slot_key) ? "checked" : ""}>
          Show ${esc(s.title)} overlay (${(s.predictions || []).length})
        </label>
      `).join("");
      toggles.querySelectorAll("[data-overlay-toggle]").forEach(cb => {
        cb.addEventListener("change", () => {
          if (cb.checked) visibleOverlays.add(cb.dataset.overlayToggle);
          else visibleOverlays.delete(cb.dataset.overlayToggle);
          renderOverlays();
        });
      });
    }
    renderOverlays();

    const stepsEl = document.getElementById("wf-op-steps");
    if (stepsEl) {
      stepsEl.innerHTML = (c.steps || []).map(s => `
        <article class="cw-card" data-testid="wf-op-step-${esc(s.slot_key)}">
          <div class="cw-card-head">
            <strong>${esc(s.title)}</strong>
            <span class="cw-status-pill" data-tone="${s.outcome === "clear" ? "clear" : s.outcome === "concern" ? "concern" : "review"}">${esc(s.outcome)}</span>
          </div>
          <p class="a-help">${esc(s.reason_text)}</p>
          <div class="cw-toolbar">
            <button type="button" class="a-btn" data-tool-fb="${esc(s.slot_key)}" data-verdict="correct">Correct</button>
            <button type="button" class="a-btn" data-tool-fb="${esc(s.slot_key)}" data-verdict="false_alarm">False alarm</button>
            <button type="button" class="a-btn" data-tool-fb="${esc(s.slot_key)}" data-verdict="missed_item">Missed item</button>
          </div>
        </article>
      `).join("");
      stepsEl.querySelectorAll("[data-tool-fb]").forEach(btn => {
        btn.addEventListener("click", async () => {
          showError("");
          try {
            await api(`/api/workflows/${encodeURIComponent(boot.id)}/cases/${encodeURIComponent(currentCase.id)}/feedback`, {
              method: "POST",
              body: JSON.stringify({
                slot_key: btn.dataset.toolFb,
                verdict: btn.dataset.verdict,
                note: document.getElementById("wf-op-note")?.value || ""
              })
            });
            const st = document.getElementById("wf-op-review-status");
            if (st) st.textContent = `Sent "${btn.dataset.verdict}" feedback to ${btn.dataset.toolFb} project as pending review (model weights unchanged).`;
          } catch (err) {
            showError(err.message || "Could not record tool feedback.");
          }
        });
      });
    }

    const revStatus = document.getElementById("wf-op-review-status");
    if (revStatus) {
      revStatus.textContent = `Review status: ${c.review_status}` + (c.resolved_outcome ? ` (${c.resolved_outcome})` : "");
    }
  }

  document.getElementById("wf-op-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    showError("");
    const file = document.getElementById("wf-op-file")?.files?.[0];
    if (!file) { showError("Choose a photo first."); return; }
    const fd = new FormData();
    fd.append("image", file);
    fd.append("view_confirmed", document.getElementById("wf-op-view-confirmed")?.checked ? "true" : "false");
    fd.append("idempotency_key", `op-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    try {
      const res = await api(`/api/workflows/${encodeURIComponent(boot.id)}/cases`, { method: "POST", body: fd });
      renderCase(res.case);
    } catch (err) {
      showError(err.message || "Could not submit photo.");
    }
  });

  document.querySelectorAll("[data-case-action]").forEach(btn => {
    btn.addEventListener("click", async () => {
      if (!currentCase) return;
      showError("");
      try {
        const res = await api(`/api/workflows/${encodeURIComponent(boot.id)}/cases/${encodeURIComponent(currentCase.id)}/review`, {
          method: "POST",
          body: JSON.stringify({
            action: btn.dataset.caseAction,
            outcome: btn.dataset.outcome || "",
            note: document.getElementById("wf-op-note")?.value || "",
            review_revision: currentCase.review_revision
          })
        });
        renderCase(res.case);
      } catch (err) {
        showError(err.message || "Could not record review decision.");
      }
    });
  });
})();
