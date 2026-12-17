/* 5-stage no-code combined workflow builder (Build -> Examples -> Teach -> Test -> Use). */
(() => {
  "use strict";
  const { api, esc } = window.AthenaApp;

  const state = {
    workflow: null,
    reusableApps: [],
    activeStage: "build",
    activeExampleSlot: 0,
    slots: [
      {
        slot_key: "damage",
        title: "Find damage",
        mode: "new",
        check_kind: "presence_concern",
        project_id: null,
        app_id: null,
        worked_example: {
          prompt: "Where is the damage?",
          negative_label: "No damage seen",
          unclear_label: "Can’t tell",
          hint: "Draw a box around dents, tears, or crushed corners. Mark intact packages as No damage seen."
        },
        absence_rule_validated: true
      },
      {
        slot_key: "label",
        title: "Check for a label",
        mode: "new",
        check_kind: "absence_concern",
        project_id: null,
        app_id: null,
        worked_example: {
          prompt: "Can you see the label?",
          negative_label: "Label missing",
          unclear_label: "Can’t tell",
          hint: "Draw a box around the shipping label. Only mark Label missing when the label area is clearly visible."
        },
        absence_rule_validated: true
      }
    ]
  };

  const statusEl = document.getElementById("cw-save-status");
  const errorEl = document.getElementById("cw-error-banner");
  const slotsEl = document.getElementById("cw-slots-container");

  function setStatus(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  function showError(msg) {
    if (!errorEl) return;
    if (!msg) {
      errorEl.hidden = true;
      errorEl.textContent = "";
      return;
    }
    errorEl.textContent = msg;
    errorEl.hidden = false;
  }

  function switchStage(stage) {
    state.activeStage = stage;
    document.querySelectorAll("[data-stage]").forEach(btn => {
      if (btn.dataset.stage === stage) btn.setAttribute("aria-current", "step");
      else btn.removeAttribute("aria-current");
    });
    document.querySelectorAll("[data-stage-panel]").forEach(panel => {
      panel.hidden = panel.dataset.stagePanel !== stage;
    });
    if (stage === "use" && state.workflow) loadPreview();
    if (stage === "test" && state.workflow) refreshVersionInfo();
  }

  document.querySelectorAll("[data-stage]").forEach(btn => {
    btn.addEventListener("click", () => switchStage(btn.dataset.stage));
  });

  function renderSlots() {
    if (!slotsEl) return;
    slotsEl.innerHTML = state.slots.map((slot, idx) => {
      const appOptions = state.reusableApps.map(a =>
        `<option value="${esc(a.id)}" ${slot.app_id === a.id ? "selected" : ""}>${esc(a.name)} (${esc(a.project_name)} v${a.model_version})</option>`
      ).join("");
      return `
        <article class="cw-card" data-slot-index="${idx}" data-testid="cw-slot-card-${idx}">
          <div class="cw-card-head">
            <div>
              <span class="cw-status-pill">${idx === 0 ? "First check" : "Second check"}</span>
              <h3 class="a-h3" style="margin-top:6px;">${esc(slot.title)}</h3>
            </div>
            <div class="cw-toolbar">
              <button type="button" class="a-btn" data-slot-swap="${idx}" aria-label="Swap order of ${esc(slot.title)}">${idx === 0 ? "Move down" : "Move up"}</button>
            </div>
          </div>
          <div class="cw-field">
            <label for="cw-slot-title-${idx}">Check name</label>
            <input type="text" id="cw-slot-title-${idx}" data-slot-title="${idx}" value="${esc(slot.title)}" maxlength="120">
          </div>
          <div class="cw-field">
            <label for="cw-slot-mode-${idx}">How should this check work?</label>
            <select id="cw-slot-mode-${idx}" data-slot-mode="${idx}">
              <option value="new" ${slot.mode === "new" ? "selected" : ""}>Teach a new photo tool</option>
              <option value="reuse" ${slot.mode === "reuse" ? "selected" : ""}>Use an existing approved tool</option>
            </select>
          </div>
          ${slot.mode === "reuse" ? `
            <div class="cw-field">
              <label for="cw-slot-app-${idx}">Select approved tool</label>
              <select id="cw-slot-app-${idx}" data-slot-app="${idx}">
                <option value="">Choose an approved photo tool…</option>
                ${appOptions}
              </select>
            </div>
          ` : `
            <p class="a-help">${slot.project_id ? `Linked to project ${esc(slot.project_id.slice(0, 8))}…` : "A new photo project will be created automatically when you save."}</p>
          `}
        </article>
      `;
    }).join("");

    slotsEl.querySelectorAll("[data-slot-title]").forEach(el => {
      el.addEventListener("input", () => {
        state.slots[Number(el.dataset.slotTitle)].title = el.value;
      });
    });
    slotsEl.querySelectorAll("[data-slot-mode]").forEach(el => {
      el.addEventListener("change", () => {
        const i = Number(el.dataset.slotMode);
        if (state.slots[i].project_id && !window.confirm("Switch this check's mode? Existing project data stays safe, but this slot's link will change.")) {
          el.value = state.slots[i].mode;
          return;
        }
        state.slots[i].mode = el.value;
        if (el.value === "new") state.slots[i].app_id = null;
        renderSlots();
      });
    });
    slotsEl.querySelectorAll("[data-slot-app]").forEach(el => {
      el.addEventListener("change", () => {
        const i = Number(el.dataset.slotApp);
        const app = state.reusableApps.find(a => a.id === el.value);
        state.slots[i].app_id = app ? app.id : null;
        state.slots[i].project_id = app ? app.project_id : null;
      });
    });
    slotsEl.querySelectorAll("[data-slot-swap]").forEach(el => {
      el.addEventListener("click", () => {
        [state.slots[0], state.slots[1]] = [state.slots[1], state.slots[0]];
        renderSlots();
      });
    });

    const tab0 = document.getElementById("cw-example-tab-0");
    const tab1 = document.getElementById("cw-example-tab-1");
    if (tab0) tab0.textContent = state.slots[0].title;
    if (tab1) tab1.textContent = state.slots[1].title;
    renderWorkedExample();
  }

  function renderWorkedExample() {
    const slot = state.slots[state.activeExampleSlot] || state.slots[0];
    const we = slot.worked_example || {};
    const pEl = document.getElementById("cw-worked-prompt");
    const hEl = document.getElementById("cw-worked-hint");
    if (pEl) pEl.textContent = we.prompt || `Review examples for ${slot.title}`;
    if (hEl) hEl.textContent = we.hint || "Draw boxes around items to spot, or mark No issue / Can’t tell.";
  }

  document.querySelectorAll("[data-example-slot]").forEach(btn => {
    btn.addEventListener("click", () => {
      state.activeExampleSlot = Number(btn.dataset.exampleSlot);
      document.querySelectorAll("[data-example-slot]").forEach(b =>
        b.setAttribute("aria-pressed", b === btn ? "true" : "false")
      );
      renderWorkedExample();
    });
  });

  async function saveDraft(advanceToExamples = false) {
    showError("");
    setStatus("Saving workflow…");
    const name = (document.getElementById("cw-name")?.value || "Check a package").trim();
    const payloadSlots = state.slots.map(s => {
      const out = {
        slot_key: s.slot_key,
        title: s.title,
        mode: s.mode,
        check_kind: s.check_kind,
        project_id: s.project_id,
        app_id: s.app_id,
        worked_example: s.worked_example || {},
        absence_rule_validated: s.absence_rule_validated !== false
      };
      if (s.mode === "new" && !s.project_id) {
        out.new_project = {
          name: `${name} · ${s.title}`,
          task: `Photo check for ${s.title}`,
          labels_text: s.slot_key === "damage" ? "dent, tear, crush" : "shipping_label"
        };
      }
      return out;
    });

    try {
      let resp;
      if (!state.workflow) {
        resp = await api("/api/workflows", {
          method: "POST",
          body: JSON.stringify({ name, slots: payloadSlots })
        });
      } else {
        resp = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}`, {
          method: "PATCH",
          body: JSON.stringify({ revision: state.workflow.revision, name, slots: payloadSlots })
        });
      }
      state.workflow = resp.workflow;
      state.slots = resp.workflow.slots;
      renderSlots();
      setStatus(`Saved (${state.workflow.name} · rev ${state.workflow.revision}).`);
      const opLink = document.getElementById("cw-open-operator-link");
      if (opLink) opLink.href = `/workflows/${encodeURIComponent(state.workflow.slug)}/check`;
      if (advanceToExamples) switchStage("examples");
    } catch (err) {
      showError(err.message || "Could not save workflow.");
      setStatus("Save failed.");
    }
  }

  document.getElementById("cw-save-draft-btn")?.addEventListener("click", () => saveDraft(true));
  document.getElementById("cw-to-teach-btn")?.addEventListener("click", () => switchStage("teach"));
  document.getElementById("cw-to-test-btn")?.addEventListener("click", () => switchStage("test"));

  // Sample project (B06)
  document.getElementById("cw-load-sample-btn")?.addEventListener("click", async () => {
    showError("");
    setStatus("Creating labelled sample project…");
    try {
      const res = await api("/api/projects/sample-package", { method: "POST", body: "{}" });
      setStatus(`Created sample project "${res.project.name}" with ${res.asset_count} labelled photos (kept separate from real work).`);
    } catch (err) {
      showError(err.message || "Could not create sample project.");
    }
  });

  // Shared photo batch upload (B01)
  const dropzone = document.getElementById("cw-batch-dropzone");
  const batchInput = document.getElementById("cw-batch-input");
  async function uploadBatch(files) {
    if (!files || !files.length) return;
    if (!state.workflow) await saveDraft(false);
    if (!state.workflow) return;
    showError("");
    const fd = new FormData();
    [...files].forEach(f => fd.append("files", f));
    fd.append("permission_to_use", document.getElementById("cw-permission-check")?.checked ? "true" : "false");
    const resEl = document.getElementById("cw-batch-result");
    if (resEl) resEl.textContent = "Uploading photos to both tools…";
    try {
      const data = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/photos/batch`, {
        method: "POST",
        body: fd
      });
      if (resEl) {
        resEl.textContent = `Imported ${data.accepted_count} photo(s) into both tools.` +
          (data.rejected_count ? ` Rejected ${data.rejected_count} file(s).` : "");
      }
      const thumbs = document.getElementById("cw-batch-thumbs");
      if (thumbs) {
        const itemsHtml = (data.accepted || []).map(item => `
          <div class="cw-thumb">
            <div class="cw-thumb-meta">
              <strong>${esc(item.filename)}</strong>
              <span>Group: ${esc(item.capture_group)}</span>
            </div>
          </div>
        `).join("") + (data.rejected || []).map(item => `
          <div class="cw-thumb">
            <div class="cw-thumb-meta">
              <strong>${esc(item.filename)}</strong>
              <span style="color:var(--danger,#b91c1c);">${esc(item.error)}</span>
            </div>
          </div>
        `).join("");
        thumbs.innerHTML = itemsHtml;
      }
    } catch (err) {
      showError(err.message || "Batch upload failed.");
    }
  }

  dropzone?.addEventListener("click", e => {
    if (e.target.tagName !== "INPUT" && e.target.tagName !== "LABEL") batchInput?.click();
  });
  dropzone?.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); batchInput?.click(); }
  });
  batchInput?.addEventListener("change", () => uploadBatch(batchInput.files));

  // Coordinated splits (B03)
  document.getElementById("cw-split-btn")?.addEventListener("click", async () => {
    if (!state.workflow) return;
    showError("");
    try {
      const data = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/splits`, {
        method: "POST",
        body: JSON.stringify({ seed: 42 })
      });
      const el = document.getElementById("cw-split-result");
      if (el) {
        const c = data.split_counts || {};
        el.textContent = `Coordinated ${data.group_count} package groups (seed ${data.seed}): ` +
          `Train ${c.train || 0}, Check ${c.val || 0}, Test ${c.test || 0}, Untouched final holdout ${c.final_holdout || 0}.`;
      }
    } catch (err) {
      showError(err.message || "Could not build coordinated splits.");
    }
  });

  // Combined Teach (B04)
  document.getElementById("cw-teach-btn")?.addEventListener("click", async () => {
    if (!state.workflow) await saveDraft(false);
    if (!state.workflow) return;
    showError("");
    try {
      const data = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/teach`, {
        method: "POST",
        body: "{}"
      });
      const container = document.getElementById("cw-teach-status");
      if (container) {
        container.innerHTML = (data.slots || []).map(s => `
          <div class="cw-card">
            <strong>${esc(s.title)}</strong>
            <span class="cw-status-pill">${esc(s.status)}</span>
            ${s.error ? `<p class="a-help">${esc(s.error)}</p>` : ""}
          </div>
        `).join("");
      }
    } catch (err) {
      showError(err.message || "Could not start teaching.");
    }
  });

  function refreshVersionInfo() {
    const el = document.getElementById("cw-version-info");
    if (!el || !state.workflow) return;
    const latest = state.workflow.latest_version;
    const active = state.workflow.active_version;
    if (!latest) {
      el.textContent = "No frozen version yet. Freeze both approved tools to run a combined test.";
    } else {
      el.textContent = `Latest frozen version: v${latest.version} (${latest.test_passed ? "combined test passed" : "needs combined test"}). ` +
        (active ? `Active for operators: v${active.version}.` : "Not activated yet.");
    }
  }

  document.getElementById("cw-freeze-btn")?.addEventListener("click", async () => {
    if (!state.workflow) return;
    showError("");
    try {
      await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/versions`, { method: "POST", body: "{}" });
      const detail = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}`);
      state.workflow = detail.workflow;
      refreshVersionInfo();
      setStatus("Version frozen. Upload a fresh photo to run a combined test.");
    } catch (err) {
      showError(err.message || "Could not freeze version.");
    }
  });

  document.getElementById("cw-test-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    if (!state.workflow || !state.workflow.latest_version) {
      showError("Freeze a version first before running a combined test.");
      return;
    }
    const file = document.getElementById("cw-test-file")?.files?.[0];
    if (!file) { showError("Choose a fresh photo to test."); return; }
    showError("");
    const fd = new FormData();
    fd.append("image", file);
    fd.append("version_id", state.workflow.latest_version.id);
    fd.append("is_test_run", "true");
    fd.append("view_confirmed", document.getElementById("cw-test-view-confirmed")?.checked ? "true" : "false");
    try {
      const res = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/cases`, { method: "POST", body: fd });
      const c = res.case;
      const out = document.getElementById("cw-test-output");
      if (out) {
        out.hidden = false;
        out.innerHTML = `
          <div class="cw-banner" data-rec="${esc(c.recommendation)}">
            <strong>${esc(c.recommendation_label)}</strong>
            <p>${esc(c.summary_text)}</p>
          </div>
        `;
      }
      const detail = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}`);
      state.workflow = detail.workflow;
      refreshVersionInfo();
    } catch (err) {
      showError(err.message || "Combined test failed.");
    }
  });

  document.getElementById("cw-activate-btn")?.addEventListener("click", async () => {
    if (!state.workflow || !state.workflow.latest_version) {
      showError("Freeze and test a version before activating.");
      return;
    }
    showError("");
    try {
      const res = await api(
        `/api/workflows/${encodeURIComponent(state.workflow.id)}/versions/${encodeURIComponent(state.workflow.latest_version.id)}/activate`,
        { method: "POST", body: JSON.stringify({ note: "Activated from workflow builder" }) }
      );
      state.workflow = res.workflow;
      refreshVersionInfo();
      setStatus("Workflow activated for operators.");
      switchStage("use");
    } catch (err) {
      showError(err.message || "Activation failed.");
    }
  });

  async function loadPreview() {
    if (!state.workflow) return;
    try {
      const data = await api(`/api/workflows/${encodeURIComponent(state.workflow.id)}/preview`);
      const container = document.getElementById("cw-preview-container");
      if (!container) return;
      const ex = data.examples || {};
      container.innerHTML = Object.entries(ex).map(([k, v]) => `
        <div class="cw-banner" data-rec="${esc(v.recommendation)}">
          <strong>${esc(v.recommendation_label)}</strong>
          <p>${esc(v.summary_text)}</p>
          <small>${esc(v.action_hint || "")}</small>
        </div>
      `).join("");
    } catch (_) {}
  }

  // Initial load
  api("/api/workflows").then(data => {
    state.reusableApps = data.reusable_photo_apps || [];
    const params = new URLSearchParams(window.location.search);
    const wantedId = params.get("workflow");
    const existing = wantedId
      ? (data.workflows || []).find(w => w.id === wantedId)
      : (data.workflows || [])[0];
    if (existing) {
      state.workflow = existing;
      state.slots = existing.slots;
      const nameInput = document.getElementById("cw-name");
      if (nameInput) nameInput.value = existing.name;
      const opLink = document.getElementById("cw-open-operator-link");
      if (opLink) opLink.href = `/workflows/${encodeURIComponent(existing.slug)}/check`;
      setStatus(`Loaded workflow "${existing.name}" (rev ${existing.revision}).`);
    }
    renderSlots();
  }).catch(() => renderSlots());
})();
