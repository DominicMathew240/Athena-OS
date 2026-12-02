/* T34 + T35: Operations review queue, correction capture, verified negatives,
   and recording/session-aware dataset split preview. */
(() => {
  "use strict";
  const { api } = window.AthenaApp;
  const { gate } = window.Athena;
  const section = document.getElementById("review-queue-section");
  if (!section) return;

  const byId = id => document.getElementById(id);
  const statusEl = byId("review-queue-status");
  const errorEl = byId("review-queue-error");
  const captureEl = byId("review-queue-capture");
  const summaryEl = byId("review-queue-summary");
  const controlsEl = byId("review-queue-controls");
  const listEl = byId("review-queue-list");
  const negEl = byId("review-queue-negative-form");
  const splitsEl = byId("review-splits-panel");

  const KIND_LABELS = {
    miss: "Missed crossing",
    extra: "Extra crossing",
    matched: "Matched crossing",
    verified_negative: "Verified negative",
    operator: "Operator example"
  };

  const SPLIT_LABELS = {
    train: "Training",
    val: "Checking",
    test: "Final test"
  };

  let currentDraft = null;
  let lastExecution = null;
  let activeTab = "candidate";     // "candidate" | "verified" | "rejected"
  let polarityFilter = "";         // "" | "positive" | "negative"
  let includeDense = false;
  let splitGrouping = "by_recording";
  let busy = false;
  let lastQueueItems = [];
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

  function formatTimestamp(iso) {
    if (!iso) return "";
    const parsed = new Date(iso);
    if (Number.isNaN(parsed.getTime())) return String(iso);
    return parsed.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
  }

  function renderCaptureStrip() {
    if (!captureEl) return;
    captureEl.replaceChildren();
    const opId = currentDraft?.operation_id;
    const exec = lastExecution;
    if (!opId || !exec || exec.status !== "succeeded") {
      captureEl.hidden = true;
      return;
    }
    captureEl.hidden = false;
    const btn = gate(el("button", {
      class: "a-btn",
      type: "button",
      text: "Capture misses and extras for review",
      "data-testid": "capture-examples-btn"
    }), "label");
    if (btn.tagName === "BUTTON") {
      btn.addEventListener("click", () => runAction("Capturing diagnosis examples…", async () => {
        const res = await api(`/api/operation-executions/${exec.id}/learning-examples/capture`, {
          method: "POST",
          json: { include_matched: false }
        });
        await refreshAll();
        const createdCount = res.counts?.created ?? 0;
        const existingCount = res.counts?.existing ?? 0;
        statusEl.textContent = `Captured ${createdCount} new pending review item(s) (${existingCount} already in queue).`;
        document.dispatchEvent(new CustomEvent("athena:review-updated", { detail: { operationId: currentDraft?.operation_id } }));
      }));
    }
    captureEl.append(
      el("p", {
        class: "a-help",
        text: "A diagnosis run finished. Capture its misses and extras into the pending review queue without touching accepted truth yet."
      }),
      btn
    );
  }

  function renderSummary(counts, policy) {
    if (!summaryEl) return;
    summaryEl.replaceChildren();
    const c = counts || { candidate: 0, positive_verified: 0, negative_verified: 0, rejected: 0 };
    const grid = el("div", { class: "rq-counts" },
      el("div", { class: "rq-count-card" },
        el("span", { class: "rq-count-label", text: "Pending review" }),
        el("strong", { class: "rq-count-value", "data-testid": "rq-count-candidate", text: c.candidate })
      ),
      el("div", { class: "rq-count-card" },
        el("span", { class: "rq-count-label", text: "Accepted positive" }),
        el("strong", { class: "rq-count-value", "data-testid": "rq-count-positive", text: c.positive_verified })
      ),
      el("div", { class: "rq-count-card" },
        el("span", { class: "rq-count-label", text: "Accepted negative" }),
        el("strong", { class: "rq-count-value", "data-testid": "rq-count-negative", text: c.negative_verified })
      ),
      el("div", { class: "rq-count-card" },
        el("span", { class: "rq-count-label", text: "Rejected" }),
        el("strong", { class: "rq-count-value", "data-testid": "rq-count-rejected", text: c.rejected })
      )
    );
    summaryEl.append(grid);
    if (activeTab === "candidate" && policy) {
      const msg = policy.total_pending === 0
        ? "No pending proposals in the review queue."
        : `Showing ${policy.shown} of ${policy.total_pending} pending proposals · ${policy.suppressed_nearby} nearby duplicate frame(s) held back (${policy.min_spacing_seconds}s spacing, balanced across recordings).`;
      summaryEl.append(el("p", { class: "a-help rq-policy-line", text: msg }));
    }
  }

  function renderControls() {
    if (!controlsEl) return;
    controlsEl.replaceChildren();
    const tabs = el("div", { class: "rq-tabs", role: "tablist", "aria-label": "Review queue view" });
    for (const [key, label] of [["candidate", "Pending queue"], ["verified", "Accepted truth"], ["rejected", "Rejected"]]) {
      const btn = el("button", {
        type: "button",
        class: key === activeTab ? "a-btn a-btn--primary" : "a-btn",
        role: "tab",
        "aria-selected": key === activeTab ? "true" : "false",
        "data-testid": `rq-tab-${key}`,
        text: label
      });
      btn.addEventListener("click", () => {
        if (activeTab === key) return;
        activeTab = key;
        refreshQueueOnly();
      });
      tabs.append(btn);
    }

    const polSelect = el("select", { class: "a-select rq-select", "aria-label": "Filter polarity", "data-testid": "rq-polarity-filter" },
      el("option", { value: "", text: "All polarities" }),
      el("option", { value: "positive", text: "Positive only" }),
      el("option", { value: "negative", text: "Negative only" })
    );
    polSelect.value = polarityFilter;
    polSelect.addEventListener("change", () => {
      polarityFilter = polSelect.value;
      refreshQueueOnly();
    });

    const filters = el("div", { class: "rq-filters" }, polSelect);

    if (activeTab === "candidate") {
      const denseInput = el("input", { type: "checkbox", "data-testid": "rq-dense-toggle" });
      denseInput.checked = includeDense;
      denseInput.addEventListener("change", () => {
        includeDense = denseInput.checked;
        refreshQueueOnly();
      });
      filters.append(el("label", { class: "a-check rq-dense" }, denseInput, el("span", { text: "Include closely spaced frames" })));

      if (lastQueueItems.length > 0) {
        const bulkVerify = gate(el("button", {
          type: "button",
          class: "a-btn",
          text: `Verify shown (${lastQueueItems.length})`,
          "data-testid": "rq-bulk-verify"
        }), "train");
        if (bulkVerify.tagName === "BUTTON") {
          bulkVerify.addEventListener("click", () => runBulkStatus("verified"));
        }
        const bulkReject = gate(el("button", {
          type: "button",
          class: "a-btn",
          text: `Reject shown (${lastQueueItems.length})`,
          "data-testid": "rq-bulk-reject"
        }), "train");
        if (bulkReject.tagName === "BUTTON") {
          bulkReject.addEventListener("click", () => runBulkStatus("rejected"));
        }
        filters.append(bulkVerify, bulkReject);
      }
    }

    controlsEl.append(tabs, filters);
  }

  async function runSingleStatus(item, nextStatus) {
    await runAction(`Marking example as ${nextStatus}…`, async () => {
      await api(`/api/operation-learning-examples/${item.id}/status`, {
        method: "POST",
        json: { status: nextStatus }
      });
      await refreshAll();
      statusEl.textContent = `Example marked as ${nextStatus}.`;
      document.dispatchEvent(new CustomEvent("athena:review-updated", { detail: { operationId: currentDraft?.operation_id } }));
    });
  }

  async function runBulkStatus(nextStatus) {
    const opId = currentDraft?.operation_id;
    const ids = lastQueueItems.map(r => r.id);
    if (!opId || !ids.length) return;
    await runAction(`Updating ${ids.length} example(s)…`, async () => {
      const res = await api(`/api/operations/${opId}/review-queue/bulk`, {
        method: "POST",
        json: { example_ids: ids, status: nextStatus }
      });
      await refreshAll();
      statusEl.textContent = `Updated ${res.updated_count ?? ids.length} example(s) to ${nextStatus}.`;
      document.dispatchEvent(new CustomEvent("athena:review-updated", { detail: { operationId: currentDraft?.operation_id } }));
    });
  }

  function renderQueueList(items) {
    if (!listEl) return;
    listEl.replaceChildren();
    if (!items.length) {
      const msg = activeTab === "candidate"
        ? "No pending review proposals right now."
        : `No ${activeTab} examples match this filter.`;
      listEl.append(el("li", { class: "a-help", text: msg }));
      return;
    }
    for (const item of items) {
      const kindText = KIND_LABELS[item.selection_kind] || item.selection_kind;
      const polarityText = item.polarity === "negative" ? "Negative" : "Positive";
      const authorName = (item.author && (item.author.username || item.author)) || "Operator";
      const verifierName = item.verified_by && (item.verified_by.username || item.verified_by);
      const sourceText = item.source_label || item.site_name || `Recording ${String(item.recording_sha256 || "").slice(0, 8)}`;
      const provParts = [
        `${polarityText} · ${kindText}`,
        `at ${Number(item.time_pts || 0).toFixed(2)}s`,
        `Source: ${sourceText}`,
        `By ${authorName} (${formatTimestamp(item.created_at)})`
      ];
      if (verifierName) {
        provParts.push(`Reviewed by ${verifierName} (${formatTimestamp(item.verified_at)})`);
      }

      const actions = el("div", { class: "rq-row-actions" });
      if (item.status !== "verified") {
        const verifyBtn = gate(el("button", {
          type: "button",
          class: "a-btn a-btn--primary",
          text: "Verify",
          "data-testid": "rq-verify-item"
        }), "train");
        if (verifyBtn.tagName === "BUTTON") {
          verifyBtn.addEventListener("click", () => runSingleStatus(item, "verified"));
        }
        actions.append(verifyBtn);
      }
      if (item.status !== "rejected") {
        const rejectBtn = gate(el("button", {
          type: "button",
          class: "a-btn",
          text: "Reject",
          "data-testid": "rq-reject-item"
        }), "train");
        if (rejectBtn.tagName === "BUTTON") {
          rejectBtn.addEventListener("click", () => runSingleStatus(item, "rejected"));
        }
        actions.append(rejectBtn);
      }
      if (item.status !== "candidate") {
        const reopenBtn = gate(el("button", {
          type: "button",
          class: "a-btn",
          text: "Return to pending",
          "data-testid": "rq-reopen-item"
        }), "train");
        if (reopenBtn.tagName === "BUTTON") {
          reopenBtn.addEventListener("click", () => runSingleStatus(item, "candidate"));
        }
        actions.append(reopenBtn);
      }

      const details = [provParts.join(" · ")];
      if (item.note) details.push(`Note: ${item.note}`);
      else if (item.evidence?.label) details.push(`Evidence: ${item.evidence.label}`);

      listEl.append(el("li", { class: "op-row" },
        el("div", { class: "op-row-main" },
          el("strong", { text: `${kindText} (${polarityText})` }),
          el("span", { class: "a-help", text: details.join(" — ") }),
          actions
        ),
        el("span", { class: "a-tag", text: item.status === "verified" ? "Verified truth" : item.status === "rejected" ? "Rejected" : "Pending" })
      ));
    }
  }

  function renderNegativeForm() {
    if (!negEl) return;
    negEl.replaceChildren();
    const opId = currentDraft?.operation_id;
    const recordingId = lastExecution?.recording_id || null;
    const recordingSha = lastExecution?.recording_sha256 || currentDraft?.recording?.sha256 || null;
    if (!opId) return;

    const heading = el("h3", { class: "rq-subheading", text: "Add verified negative frame" });
    if (!recordingId && !recordingSha) {
      negEl.append(heading, el("p", {
        class: "a-help",
        text: "Attach a recording to the draft above (or run a test recording) to add an explicit empty-scene verified negative."
      }));
      return;
    }

    const timeInput = el("input", {
      type: "number",
      step: "0.1",
      min: "0",
      value: "0.0",
      class: "a-input rq-num-input",
      id: "rq-negative-time",
      "data-testid": "rq-negative-time"
    });
    const noteInput = el("input", {
      type: "text",
      placeholder: "e.g. Empty entrance before shift start",
      class: "a-input",
      id: "rq-negative-note",
      "data-testid": "rq-negative-note"
    });
    const submitBtn = gate(el("button", {
      type: "submit",
      class: "a-btn",
      text: "Save verified negative",
      "data-testid": "rq-add-negative"
    }), "label");

    const form = el("form", { class: "rq-neg-form" },
      el("div", { class: "rq-neg-fields" },
        el("label", { class: "a-field", for: "rq-negative-time" },
          el("span", { text: "Recording time (seconds)" }),
          timeInput
        ),
        el("label", { class: "a-field", for: "rq-negative-note" },
          el("span", { text: "Why it is empty (optional)" }),
          noteInput
        )
      ),
      submitBtn
    );
    form.addEventListener("submit", event => {
      event.preventDefault();
      if (submitBtn.tagName !== "BUTTON") return;
      runAction("Saving verified negative…", async () => {
        const timePts = Number(timeInput.value);
        if (!Number.isFinite(timePts) || timePts < 0) {
          throw new Error("Enter a valid time in seconds (0 or greater).");
        }
        await api(`/api/operations/${opId}/learning-examples`, {
          method: "POST",
          json: {
            ...(recordingId ? { recording_id: recordingId } : {}),
            ...(recordingSha ? { recording_sha256: recordingSha } : {}),
            time_pts: timePts,
            polarity: "negative",
            selection_kind: "verified_negative",
            note: noteInput.value.trim()
          }
        });
        noteInput.value = "";
        await refreshAll();
        statusEl.textContent = "Verified negative saved to accepted truth.";
        document.dispatchEvent(new CustomEvent("athena:review-updated", { detail: { operationId: currentDraft?.operation_id } }));
      });
    });

    negEl.append(
      heading,
      el("p", {
        class: "a-help",
        text: "Empty frames are never inferred from silence. Save an explicit negative timestamp from the attached recording to record a verified negative."
      }),
      form
    );
  }

  function renderSplits(manifest) {
    if (!splitsEl) return;
    splitsEl.replaceChildren();
    if (!currentDraft?.operation_id) return;

    const groupingSelect = el("select", {
      class: "a-select rq-select",
      "aria-label": "Split grouping rule",
      "data-testid": "rq-split-grouping"
    },
      el("option", { value: "by_recording", text: "Keep each recording in one group" }),
      el("option", { value: "by_recording_session", text: "Keep each recording and session in one group" })
    );
    groupingSelect.value = splitGrouping;
    groupingSelect.addEventListener("change", () => {
      splitGrouping = groupingSelect.value;
      refreshSplitsOnly();
    });

    splitsEl.append(
      el("div", { class: "rq-splits-head" },
        el("div", {},
          el("h3", { class: "rq-subheading", text: "Verified training groups (T35)" }),
          el("p", { class: "a-help", text: "Only verified examples enter Training, Checking, and Final test. Frames from the same source group never mix across groups." })
        ),
        groupingSelect
      )
    );

    if (!manifest) {
      splitsEl.append(el("p", { class: "a-help", text: "Loading split preview…" }));
      return;
    }

    const leakage = manifest.leakage_check || {};
    const aug = manifest.augmentation_policy || {};
    const badge = leakage.disjoint_source_groups
      ? `0 shared source groups across Training, Checking, and Final test (${manifest.unique_groups} group(s), id ${String(manifest.manifest_sha256 || "").slice(0, 10)})`
      : "Cross-group overlap detected";

    splitsEl.append(
      el("p", { class: "a-help rq-policy-line", "data-testid": "rq-split-leakage", text: badge }),
      el("p", { class: "a-help", text: aug.note || "Augmentation runs strictly after splitting on the Training group only." })
    );

    const grid = el("div", { class: "rq-counts" });
    for (const key of ["train", "val", "test"]) {
      const bucket = manifest.splits?.[key] || { count: 0, positive_count: 0, negative_count: 0, group_count: 0 };
      grid.append(el("div", { class: "rq-count-card" },
        el("span", { class: "rq-count-label", text: SPLIT_LABELS[key] || key }),
        el("strong", { class: "rq-count-value", "data-testid": `rq-split-${key}`, text: bucket.count }),
        el("span", { class: "a-help", text: `${bucket.positive_count} pos · ${bucket.negative_count} neg · ${bucket.group_count} grp` })
      ));
    }
    splitsEl.append(grid);

    for (const note of manifest.notes || []) {
      splitsEl.append(el("p", { class: "a-help rq-split-note", text: note }));
    }
    const toTeachingBtn = el("button", {
      type: "button",
      class: "a-btn",
      text: "Continue to guided training",
      "data-testid": "rq-continue-to-teaching"
    });
    toTeachingBtn.addEventListener("click", () => {
      document.dispatchEvent(new CustomEvent("athena:guide-section-focus", {
        detail: { sectionId: "teaching-section", draftId: currentDraft?.id || null }
      }));
      const target = document.getElementById("teaching-section");
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    splitsEl.append(toTeachingBtn);
  }

  async function fetchQueueData(opId) {
    const params = new URLSearchParams();
    if (polarityFilter) params.set("polarity", polarityFilter);
    if (activeTab === "candidate") {
      if (includeDense) params.set("include_dense", "1");
      const query = params.toString();
      const data = await api(`/api/operations/${opId}/review-queue${query ? `?${query}` : ""}`);
      return { counts: data.counts, items: data.items || [], policy: data.sampling_policy || null };
    }
    params.set("status", activeTab);
    const listData = await api(`/api/operations/${opId}/learning-examples?${params.toString()}`);
    const queueData = await api(`/api/operations/${opId}/review-queue?max_items=1`);
    return { counts: queueData.counts, items: listData.examples || [], policy: null };
  }

  async function refreshQueueOnly() {
    const opId = currentDraft?.operation_id;
    if (!opId) return;
    const seq = ++loadSeq;
    try {
      const data = await fetchQueueData(opId);
      if (seq !== loadSeq || currentDraft?.operation_id !== opId) return;
      lastQueueItems = data.items;
      renderSummary(data.counts, data.policy);
      renderControls();
      renderQueueList(data.items);
    } catch (problem) {
      if (errorEl) errorEl.textContent = problem.message || "Could not load the review queue.";
    }
  }

  async function refreshSplitsOnly() {
    const opId = currentDraft?.operation_id;
    if (!opId) return;
    try {
      const manifest = await api(`/api/operations/${opId}/learning-splits?grouping=${encodeURIComponent(splitGrouping)}&include_items=0`);
      if (currentDraft?.operation_id !== opId) return;
      renderSplits(manifest);
    } catch (problem) {
      if (errorEl) errorEl.textContent = problem.message || "Could not load dataset splits.";
    }
  }

  async function refreshAll() {
    const opId = currentDraft?.operation_id;
    if (!opId) return;
    clearFeedback();
    renderCaptureStrip();
    renderNegativeForm();
    const seq = ++loadSeq;
    try {
      const [queueData, manifest] = await Promise.all([
        fetchQueueData(opId),
        api(`/api/operations/${opId}/learning-splits?grouping=${encodeURIComponent(splitGrouping)}&include_items=0`)
      ]);
      if (seq !== loadSeq || currentDraft?.operation_id !== opId) return;
      lastQueueItems = queueData.items;
      renderSummary(queueData.counts, queueData.policy);
      renderControls();
      renderQueueList(queueData.items);
      renderSplits(manifest);
    } catch (problem) {
      if (errorEl) errorEl.textContent = problem.message || "Could not load review queue data.";
    }
  }

  function handleDraftChange(nextDraft) {
    const prevOp = currentDraft?.operation_id || null;
    currentDraft = nextDraft || null;
    const nextOp = currentDraft?.operation_id || null;
    if (prevOp !== nextOp) {
      lastExecution = null;
    }
    section.hidden = !nextOp;
    if (!nextOp) {
      lastQueueItems = [];
      clearFeedback();
      return;
    }
    refreshAll();
  }

  document.addEventListener("athena:draft-shown", event => handleDraftChange(event.detail));
  document.addEventListener("athena:draft-updated", event => handleDraftChange(event.detail));
  document.addEventListener("athena:execution-diagnosed", event => {
    const detail = event.detail || {};
    if (currentDraft?.operation_id && detail.operationId === currentDraft.operation_id) {
      lastExecution = detail.execution || null;
      renderCaptureStrip();
      renderNegativeForm();
    }
  });
})();
