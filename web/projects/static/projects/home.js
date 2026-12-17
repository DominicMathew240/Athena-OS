/* Home: the ask box, the AI status card, the counts and the latest inspections. */
(() => {
  "use strict";
  const { api, icon, esc, inspectionRow } = window.AthenaApp;

  const hour = new Date().getHours();
  const greeting = document.getElementById("greeting");
  if (greeting) greeting.textContent = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  const input = document.getElementById("ask-input");
  document.querySelectorAll("[data-example]").forEach(chip => {
    chip.addEventListener("click", () => { input.value = chip.dataset.example; input.focus(); });
  });
  document.getElementById("ask-form").addEventListener("submit", event => {
    if (input.value.trim().length < 4) { event.preventDefault(); input.focus(); input.placeholder = "Type a short question first, for example: How many cars are parked here?"; }
  });

  window.AthenaApp.aiStatus().then(status => {
    const name = document.getElementById("ai-status-name");
    const line = document.getElementById("ai-status-line");
    if (!status) { name.textContent = "AI model"; line.textContent = "Could not check the AI model."; return; }
    if (!status.active.configured) {
      name.textContent = "Connect your AI to start";
      line.innerHTML = `<span class="dot" data-state="down"></span>Picture reading is not ready. Open for setup.`;
      return;
    }
    name.textContent = `${status.active.label} · ${status.active.model}`;
    line.innerHTML = status.reachable
      ? `<span class="dot" data-state="ok"></span>Connected at ${esc(status.active.host)}`
      : `<span class="dot" data-state="down"></span>Not answering at ${esc(status.active.host || "no address")} — open to fix`;
  });

  const recent = document.getElementById("recent");
  api("/api/inspections/summary").then(data => {
    document.getElementById("stat-week").textContent = data.this_week;
    document.getElementById("stat-attention").textContent = data.attention;
    document.getElementById("stat-critical").textContent = data.critical;
    if (!data.recent.length) {
      recent.innerHTML = `<div class="empty" data-testid="home-recent-empty">${icon("sparkle", 26)}<strong>No inspections yet</strong>
        <p>Pick a ready-made check above, or type a question. Your first report takes about a minute.</p>
        <a class="a-btn a-btn--primary" href="/inspect/new" data-testid="home-empty-start">${icon("plus", 18)}Start your first inspection</a></div>`;
      return;
    }
    recent.innerHTML = `<div class="insp-list">${data.recent.map(inspectionRow).join("")}</div>`;
  }).catch(error => {
    recent.innerHTML = `<div class="empty"><p>${esc(error.message)}</p></div>`;
  });

  const HOME_OUTCOMES = {
    vision: {
      status: "Checking live status…",
      title: "Object & Defect Detection",
      summary: "Label equipment, parts or surface defects in your pictures, combine two photo checks into one decision, teach a detector on your hardware and publish a check screen.",
      data: "JPEG, PNG or WebP pictures + boxes",
      quality: "Found vs missed items and false alarms on held-out pictures",
      steps: "Build · Examples · Teach · Test · Use",
      href: "/workflows/builder"
    },
    text: {
      status: "Checking live status…",
      title: "Sort Messages by Topic",
      summary: "Upload a CSV of short messages and their labels. Athena learns to sort new messages into your categories and tests on unseen messages.",
      data: "CSV with text and label columns",
      quality: "Accuracy and confused categories on unseen messages",
      steps: "Build · Examples · Teach · Test · Use",
      href: "/detectors?recipe=text-classification"
    },
    audio: {
      status: "Available now in custom projects",
      title: "Acoustic Event Detection",
      summary: "Upload recordings of a healthy motor and known faults. Athena learns to classify characteristic sounds or flag unusual sounds against a normal baseline.",
      data: "WAV recordings + event labels",
      quality: "Missed sound events and false alarms",
      steps: "Choose a goal · Add examples · Teach with labels · Train · Check on held-out examples · Use and improve",
      href: "/detectors?recipe=audio"
    },
    ocr: {
      status: "Available now in custom projects",
      title: "Handwriting & Form Reading",
      summary: "Upload handwritten forms or line crops, correct recognized text and fine-tune a reader for your handwriting style or document type.",
      data: "Handwritten forms or line pictures + corrected transcripts",
      quality: "Character and word errors on unseen pages",
      steps: "Choose a goal · Add forms · Correct transcripts · Train · Check errors · Use and improve",
      href: "/detectors?recipe=ocr"
    },
    documents: {
      status: "Available now in custom projects",
      title: "Document Understanding",
      summary: "Upload document tables (CSV strictly; Excel where the server has the reader), define fields like name:number or invoice:date, and Athena checks a later table version against your field answers with per-field accuracy. Sorting whole documents by category and reading scanned pages are not part of this yet.",
      data: "CSV (or XLSX where supported) document tables + field definitions",
      quality: "Per-field accuracy on a later table version, unclear cells excluded",
      steps: "Choose a goal · Upload a table · Define fields · Compare versions · Check per-field accuracy · Use and improve",
      recipeKey: "document-fields",
      href: "/detectors?recipe=fields"
    },
    movements: {
      status: "Wave 3 roadmap (coming soon)",
      title: "Human Posture & Movement Recognition",
      summary: "Label approved postures and working movements. Athena finds body points with a starting model, then learns to classify movements for ergonomic review.",
      data: "Pictures or clips + body points and movement labels",
      quality: "Point accuracy and missed movements",
      steps: "Choose a goal · Add clips · Mark postures · Train · Check errors · Use and improve",
      href: "/detectors?recipe=movements"
    },
    spreadsheets: {
      status: "Available now in custom projects",
      title: "Spreadsheet Prediction",
      summary: "Upload an Excel or CSV table, pick the target column you want to predict, train a model and check it against unseen rows.",
      data: "Excel or CSV spreadsheets + chosen target column",
      quality: "Prediction errors on unseen rows",
      steps: "Choose a goal · Upload spreadsheet · Pick target column · Train · Check unseen rows · Use and improve",
      href: "/detectors?recipe=spreadsheets"
    },
    signals: {
      status: "Available now in custom projects",
      title: "Signal Pattern Classification",
      summary: "Upload one CSV of labelled measurement series (a series column, one value column per time step, a label column). Athena learns to sort new series into those labels and is checked on series it has never seen. Forecasting and anomaly detection are not part of this yet.",
      data: "One wide CSV: series name, time-step value columns + label column",
      quality: "Classification accuracy and per-class precision/recall on held-out series",
      steps: "Choose a goal · Upload signal CSV · Confirm the labels · Train · Check unseen series · Use and improve",
      href: "/detectors?recipe=signals"
    }
  };

  const tablist = document.getElementById("home-outcome-tabs");
  const panel = document.getElementById("home-outcome-panel");
  if (tablist && panel) {
    const tabs = [...tablist.querySelectorAll("[data-outcome]")];
    const selectOutcome = (key, moveFocus = false) => {
      const data = HOME_OUTCOMES[key];
      if (!data) return;
      tabs.forEach(tab => {
        const active = tab.dataset.outcome === key;
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.tabIndex = active ? 0 : -1;
        if (active) {
          panel.setAttribute("aria-labelledby", tab.id);
          if (typeof tab.scrollIntoView === "function") {
            tab.scrollIntoView({ block: "nearest", inline: "nearest" });
          }
          if (moveFocus) tab.focus();
        }
      });
      document.getElementById("home-outcome-status").textContent = data.status;
      document.getElementById("home-outcome-title").textContent = data.title;
      document.getElementById("home-outcome-summary").textContent = data.summary;
      document.getElementById("home-outcome-data").textContent = data.data;
      document.getElementById("home-outcome-quality").textContent = data.quality;
      document.getElementById("home-outcome-steps").textContent = data.steps;
      document.getElementById("home-outcome-cta").setAttribute("href", data.href);
    };

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => selectOutcome(tab.dataset.outcome, false));
      tab.addEventListener("keydown", event => {
        let next = -1;
        if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
        else if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = tabs.length - 1;
        if (next >= 0) {
          event.preventDefault();
          selectOutcome(tabs[next].dataset.outcome, true);
        }
      });
    });

    const OUTCOME_RECIPES = {
      vision: "vision-detection",
      audio: "audio-classification",
      text: "text-classification",
      ocr: "handwriting-ocr",
      documents: "document-fields",
      spreadsheets: "tabular-prediction",
      signals: "signal-classification"
    };
    api("/api/capabilities").then(body => {
      const byKey = body.by_key || {};
      const pending = Number(body.pending_review_count || 0);
      if (pending > 0) {
        const homeBtn = document.getElementById("home-review-queue-btn");
        const homeCount = document.getElementById("home-review-queue-count");
        if (homeBtn && homeCount) {
          homeCount.textContent = String(pending);
          homeBtn.hidden = false;
        }
        const sbCount = document.getElementById("sb-review-count");
        if (sbCount) {
          sbCount.textContent = String(pending);
          sbCount.hidden = false;
        }
      }
      Object.entries(OUTCOME_RECIPES).forEach(([outcomeKey, recipeKey]) => {
        const cap = byKey[recipeKey];
        const entry = HOME_OUTCOMES[outcomeKey];
        if (!cap || !entry) return;
        entry.status = cap.explanation || (cap.available ? "Ready" : "Coming soon");
        if (cap.next_action && cap.next_action.href) {
          entry.href = cap.next_action.href;
        }
      });
      const activeTab = tabs.find(t => t.getAttribute("aria-selected") === "true");
      if (activeTab) selectOutcome(activeTab.dataset.outcome, false);
    }).catch(() => {});
  }

  const resumeCard = document.getElementById("home-resume-card");
  if (resumeCard) {
    const resumeTitle = document.getElementById("home-resume-title");
    const resumeDetail = document.getElementById("home-resume-detail");
    const resumeLink = document.getElementById("home-resume-link");
    const UNIT_LABELS = {
      "vision-detection": ["photo", "photos"],
      "audio-classification": ["sound clip", "sound clips"],
      "text-classification": ["message", "messages"],
      "tabular-prediction": ["row", "rows"],
      "handwriting-ocr": ["page", "pages"],
      "signal-classification": ["series", "series"],
      "document-fields": ["record", "records"]
    };
    Promise.allSettled([
      api("/api/workflows"),
      api("/api/detector-discovery/drafts"),
      api("/api/projects")
    ]).then(([wfRes, draftRes, projRes]) => {
      const workflows = wfRes.status === "fulfilled" ? (wfRes.value.workflows || []) : [];
      if (workflows.length) {
        const wf = workflows[0];
        resumeTitle.textContent = `Continue workflow: ${wf.name}`;
        resumeDetail.textContent = wf.status === "active"
          ? "Active two-tool check screen. Open the check screen or edit the workflow."
          : "Draft two-tool workflow. Pick up at Build, Examples, Teach, Test, or Use.";
        resumeLink.href = wf.status === "active"
          ? `/workflows/${encodeURIComponent(wf.slug)}/check`
          : `/workflows/builder?workflow=${encodeURIComponent(wf.id)}`;
        resumeLink.textContent = wf.status === "active" ? "Open check screen" : "Continue workflow";
        resumeCard.hidden = false;
        return;
      }
      const drafts = draftRes.status === "fulfilled" ? (draftRes.value.drafts || []) : [];
      const editing = drafts.find(d => d.status === "editing");
      const projects = projRes.status === "fulfilled" ? (projRes.value.projects || []) : [];
      if (editing) {
        const name = (editing.project_details && editing.project_details.name)
          || (editing.payload && editing.payload.persona && editing.payload.persona.decision_goal)
          || "Unfinished tool draft";
        resumeTitle.textContent = `Resume draft: ${name}`;
        resumeDetail.textContent = "Pick up your saved setup draft or link it to a project.";
        resumeLink.href = "/detectors/discover";
        resumeLink.textContent = "Resume draft";
        resumeCard.hidden = false;
        return;
      }
      if (projects.length) {
        const latest = projects[0];
        const count = Number(latest.image_count || 0);
        const [sing, plur] = UNIT_LABELS[latest.recipe] || ["example", "examples"];
        resumeTitle.textContent = `Resume tool: ${latest.name}`;
        resumeDetail.textContent = `${latest.task || "Custom tool"} · ${count} ${count === 1 ? sing : plur} added.`;
        resumeLink.href = `/detectors#project=${encodeURIComponent(latest.id)}`;
        resumeLink.textContent = "Open tool";
        resumeCard.hidden = false;
      }
    });
  }
})();
