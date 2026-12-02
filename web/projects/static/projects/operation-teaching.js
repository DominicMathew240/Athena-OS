/* T36: Guided model teaching integrated with operation drafts and verified T35 splits. */
(() => {
  "use strict";
  const { api } = window.AthenaApp;
  const { gate } = window.Athena;
  const section = document.getElementById("teaching-section");
  if (!section) return;

  const byId = id => document.getElementById(id);
  const statusEl = byId("teaching-status");
  const errorEl = byId("teaching-error");
  const modelsEl = byId("teaching-models-area");
  const formEl = byId("teaching-form-area");
  const jobsEl = byId("teaching-jobs-list");

  let currentDraft = null;
  let overview = null;
  let busy = false;
  let pollTimer = null;
  let selectedModelId = "";
  let selectedGrouping = "by_recording";
  let selectedPreset = "quick";
  let loadSeq = 0;

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null) continue;
      if (k === "text") node.textContent = String(v);
      else if (k === "class") node.className = String(v);
      else node.setAttribute(k, String(v));
    }
    for (const child of children) {
      if (child !== undefined && child !== null) node.append(child);
    }
    return node;
  }

  function clearFeedback() {
    if (errorEl) errorEl.textContent = "";
    if (statusEl) statusEl.textContent = "";
  }

  function stopPolling() {
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function schedulePoll(job) {
    stopPolling();
    if (!job || (job.status !== "queued" && job.status !== "running")) return;
    const opId = currentDraft?.operation_id;
    pollTimer = setTimeout(async () => {
      if (!currentDraft || currentDraft.operation_id !== opId) return;
      await refreshOverview({ quiet: true });
    }, 2000);
  }

  async function runAction(label, fn) {
    if (busy) return;
    busy = true;
    clearFeedback();
    if (statusEl) statusEl.textContent = label;
    try {
      await fn();
    } catch (problem) {
      if (errorEl) errorEl.textContent = problem.message || "Request failed.";
    } finally {
      busy = false;
    }
  }

  function renderModelsAndForm() {
    if (!modelsEl || !formEl) return;
    modelsEl.replaceChildren();
    formEl.replaceChildren();
    if (!overview || !currentDraft?.operation_id) return;

    const compatible = overview.starting_models?.compatible || [];
    const incompatible = overview.starting_models?.incompatible || [];

    if (!compatible.some(m => m.model_version_id === selectedModelId)) {
      const pinned = compatible.find(m => m.already_bound_to_operation);
      selectedModelId = pinned ? pinned.model_version_id : (compatible[0]?.model_version_id || "");
    }

    const compatCount = el("p", {
      class: "a-help",
      "data-testid": "teaching-compatible-summary",
      text: compatible.length
        ? `${compatible.length} compatible approved starting model(s) ready for this operation.`
        : "No compatible approved detection models yet. Train and approve a detector model in a picture project first."
    });
    modelsEl.append(compatCount);

    if (incompatible.length) {
      const incList = el("ul", { class: "op-rows" });
      for (const bad of incompatible) {
        incList.append(el("li", { class: "op-row" },
          el("div", { class: "op-row-main" },
            el("strong", { text: `${bad.project_name} · Model v${bad.version} (${bad.stage})` }),
            el("span", { class: "a-help", text: bad.reason || "Not compatible with this operation." })
          ),
          el("span", { class: "a-tag", text: "Unavailable" })
        ));
      }
      modelsEl.append(el("details", { class: "rq-incompatible-details" },
        el("summary", { text: `${incompatible.length} incompatible model(s) hidden from selection` }),
        incList
      ));
    }

    const active = overview.active_job;
    const modelSelect = el("select", {
      class: "a-select",
      id: "teaching-model-select",
      "data-testid": "teaching-model-select"
    });
    if (!compatible.length) {
      modelSelect.append(el("option", { value: "", text: "No compatible model available" }));
      modelSelect.disabled = true;
    } else {
      for (const m of compatible) {
        const tag = m.already_bound_to_operation ? " · pinned on operation" : "";
        modelSelect.append(el("option", {
          value: m.model_version_id,
          text: `${m.project_name} · v${m.version} (${m.backend}${tag}) · ${String(m.artifact_sha256 || "").slice(0, 8)}`
        }));
      }
      modelSelect.value = selectedModelId;
      modelSelect.addEventListener("change", () => { selectedModelId = modelSelect.value; });
    }

    const presetSelect = el("select", {
      class: "a-select",
      id: "teaching-preset-select",
      "data-testid": "teaching-preset-select"
    },
      el("option", { value: "quick", text: "Quick fine-tune (3 epochs)" }),
      el("option", { value: "balanced", text: "Balanced fine-tune (8 epochs)" })
    );
    presetSelect.value = selectedPreset;
    presetSelect.addEventListener("change", () => { selectedPreset = presetSelect.value; });

    const groupingSelect = el("select", {
      class: "a-select",
      id: "teaching-grouping-select",
      "data-testid": "teaching-grouping-select"
    },
      el("option", { value: "by_recording", text: "By recording (leakage-free)" }),
      el("option", { value: "by_recording_session", text: "By recording and session (leakage-free)" })
    );
    groupingSelect.value = selectedGrouping;
    groupingSelect.addEventListener("change", () => { selectedGrouping = groupingSelect.value; });

    const startBtn = gate(el("button", {
      type: "button",
      class: "a-btn a-btn--primary",
      text: active ? "Training job active" : "Start guided training",
      "data-testid": "teaching-start-btn",
      ...(active || !compatible.length ? { disabled: "" } : {})
    }), "train");

    if (startBtn.tagName === "BUTTON") {
      startBtn.addEventListener("click", () => runAction("Starting guided training…", async () => {
        if (!selectedModelId) throw new Error("Choose a compatible starting model first.");
        const res = await api(`/api/operations/${currentDraft.operation_id}/teaching-jobs`, {
          method: "POST",
          json: {
            base_model_version_id: selectedModelId,
            draft_id: currentDraft.id,
            grouping: selectedGrouping,
            preset: selectedPreset
          }
        });
        document.dispatchEvent(new CustomEvent("athena:guide-section-focus", {
          detail: { sectionId: "teaching-section", draftId: currentDraft.id }
        }));
        await refreshOverview({ quiet: true });
        statusEl.textContent = `Queued guided training job (${String(res.job?.id || "").slice(0, 8)}).`;
      }));
    }

    formEl.append(
      el("div", { class: "rq-neg-fields" },
        el("label", { class: "a-field", for: "teaching-model-select" },
          el("span", { text: "Compatible starting model" }),
          modelSelect
        ),
        el("label", { class: "a-field", for: "teaching-preset-select" },
          el("span", { text: "Training preset" }),
          presetSelect
        ),
        el("label", { class: "a-field", for: "teaching-grouping-select" },
          el("span", { text: "Verified split grouping" }),
          groupingSelect
        )
      ),
      startBtn
    );
  }

  function renderJobs() {
    if (!jobsEl) return;
    jobsEl.replaceChildren();
    const jobs = overview?.jobs || [];
    if (!jobs.length) {
      jobsEl.append(el("li", { class: "a-help", text: "No guided training jobs started for this operation yet." }));
      return;
    }
    for (const job of jobs) {
      const pct = Math.round((job.progress || 0) * 100);
      const dataVer = job.data_version || {};
      const cfgVer = job.config_version || {};
      const base = job.base_model || {};
      const counts = dataVer.split_counts || {};

      const lineage = el("p", {
        class: "a-help",
        text: [
          `Data manifest ${String(dataVer.split_manifest_sha256 || "").slice(0, 10)}`,
          `(${dataVer.grouping}, ${dataVer.verified_example_count || 0} verified: ${counts.train || 0}/${counts.val || 0}/${counts.test || 0} train/val/test)`,
          `· Base model v${base.version} (${String(base.artifact_sha256 || "").slice(0, 10)})`,
          `· Config ${String(cfgVer.config_sha256 || "").slice(0, 10)} (${cfgVer.config?.preset || "custom"}, ${cfgVer.config?.epochs || "?"} epochs)`
        ].join(" ")
      });

      const progressWrap = el("div", { class: "tq-progress-row" },
        el("progress", { value: String(pct), max: "100", "aria-label": "Training progress" }),
        el("span", { class: "a-help", text: `${pct}% — ${job.status_message || job.status}` })
      );

      const actions = el("div", { class: "rq-row-actions" });
      if (job.can_cancel) {
        const cancelBtn = gate(el("button", {
          type: "button",
          class: "a-btn",
          text: job.cancel_requested ? "Cancelling…" : "Cancel training",
          "data-testid": "teaching-cancel-btn",
          ...(job.cancel_requested ? { disabled: "" } : {})
        }), "train");
        if (cancelBtn.tagName === "BUTTON") {
          cancelBtn.addEventListener("click", () => runAction("Cancelling training job…", async () => {
            await api(`/api/operation-teaching-jobs/${job.id}/cancel`, { method: "POST" });
            await refreshOverview({ quiet: true });
            statusEl.textContent = "Training job cancelled cleanly.";
          }));
        }
        actions.append(cancelBtn);
      }
      if (job.can_retry) {
        const retryBtn = gate(el("button", {
          type: "button",
          class: "a-btn a-btn--primary",
          text: "Retry training",
          "data-testid": "teaching-retry-btn"
        }), "train");
        if (retryBtn.tagName === "BUTTON") {
          retryBtn.addEventListener("click", () => runAction("Retrying training job…", async () => {
            const retried = await api(`/api/operation-teaching-jobs/${job.id}/retry`, { method: "POST" });
            await refreshOverview({ quiet: true });
            statusEl.textContent = `Retried as job ${String(retried.job?.id || "").slice(0, 8)}.`;
          }));
        }
        actions.append(retryBtn);
      }

      const main = el("div", { class: "op-row-main" },
        el("strong", { text: `Guided training from Model v${base.version}${job.retried_from_id ? " (retry)" : ""}` }),
        progressWrap,
        lineage
      );
      if (job.error) main.append(el("p", { class: "a-error", text: job.error }));
      if (actions.children.length) main.append(actions);

      jobsEl.append(el("li", { class: "op-row", "data-job-id": job.id },
        main,
        el("span", { class: "a-tag", text: job.status })
      ));
    }
  }

  async function refreshOverview({ quiet = false } = {}) {
    const opId = currentDraft?.operation_id;
    if (!opId) return;
    const seq = ++loadSeq;
    if (!quiet) clearFeedback();
    try {
      const data = await api(`/api/operations/${opId}/teaching`);
      if (seq !== loadSeq || currentDraft?.operation_id !== opId) return;
      overview = data;
      renderModelsAndForm();
      renderJobs();
      schedulePoll(data.active_job);
    } catch (problem) {
      if (errorEl) errorEl.textContent = problem.message || "Could not load guided teaching state.";
    }
  }

  function handleDraftChange(nextDraft) {
    stopPolling();
    currentDraft = nextDraft || null;
    const opId = currentDraft?.operation_id || null;
    section.hidden = !opId;
    if (!opId) {
      overview = null;
      clearFeedback();
      return;
    }
    refreshOverview();
  }

  document.addEventListener("athena:draft-shown", event => handleDraftChange(event.detail));
  document.addEventListener("athena:draft-updated", event => handleDraftChange(event.detail));
  document.addEventListener("athena:review-updated", () => {
    if (currentDraft?.operation_id) refreshOverview({ quiet: true });
  });
})();
