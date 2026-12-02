/* T37: source-bound frame extraction and normalized detector box review. */
(() => {
  "use strict";
  const section = document.getElementById("training-frame-section");
  if (!section || !window.AthenaApp?.api) return;
  const { api } = window.AthenaApp;
  const byId = id => document.getElementById(id);
  const status = byId("training-frame-status");
  const error = byId("training-frame-error");
  const exampleSelect = byId("training-frame-example");
  const labelInput = byId("training-frame-label");
  const image = byId("training-frame-image");
  const canvas = byId("training-frame-canvas");
  const boxList = byId("training-frame-boxes");
  const extractButton = byId("training-frame-extract");
  const saveButton = byId("training-frame-save");
  const verifyButton = byId("training-frame-verify");
  const emptyButton = byId("training-frame-empty");
  const context = canvas.getContext("2d");
  const gate = window.Athena?.gate || (node => node);
  gate(extractButton, "label");
  gate(saveButton, "label");
  gate(verifyButton, "train");
  gate(emptyButton, "train");
  let operationId = null;
  let frame = null;
  let examples = [];
  let startPoint = null;
  let draftBox = null;
  let sequence = 0;
  let selectionSequence = 0;

  function el(tag, text, attrs = {}) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    return node;
  }

  function setError(message = "") { error.textContent = message; }
  function setStatus(message = "") { status.textContent = message; }
  function active(op) { return op && operationId === op; }
  function activeSelection(op, token) { return active(op) && token === selectionSequence; }

  function draw() {
    if (!frame || !image.complete || !image.naturalWidth) return;
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    context.clearRect(0, 0, canvas.width, canvas.height);
    const boxes = [...(frame.boxes || [])];
    if (draftBox) boxes.push(draftBox);
    boxes.forEach((box, index) => {
      const x = box.x * canvas.width;
      const y = box.y * canvas.height;
      const width = box.width * canvas.width;
      const height = box.height * canvas.height;
      context.strokeStyle = index === boxes.length - 1 && draftBox ? "#f6b73c" : "#35c990";
      context.lineWidth = Math.max(1.5, canvas.width / 320);
      context.strokeRect(x, y, width, height);
      if (box.label) {
        context.font = `${Math.max(10, canvas.width / 48)}px sans-serif`;
        context.fillStyle = "#081b16";
        context.fillRect(x, Math.max(0, y - 22), Math.max(38, context.measureText(box.label).width + 8), 22);
        context.fillStyle = "#ffffff";
        context.fillText(box.label, x + 4, Math.max(15, y - 6));
      }
    });
  }

  function renderBoxes() {
    boxList.replaceChildren();
    (frame?.boxes || []).forEach((box, index) => {
      const row = el("li", `${box.label} · x ${box.x.toFixed(3)}, y ${box.y.toFixed(3)}, w ${box.width.toFixed(3)}, h ${box.height.toFixed(3)}`);
      const remove = el("button", "Remove", { type: "button", "aria-label": `Remove ${box.label} box ${index + 1}` });
      remove.addEventListener("click", () => {
        frame.boxes.splice(index, 1);
        renderBoxes();
        draw();
      });
      row.append(" ", remove);
      boxList.append(row);
    });
    draw();
  }

  function setFrame(next) {
    frame = next;
    if (!frame) {
      startPoint = null;
      draftBox = null;
      image.removeAttribute("src");
      image.hidden = true;
      canvas.hidden = true;
      saveButton.disabled = true;
      verifyButton.disabled = true;
      emptyButton.disabled = true;
      boxList.replaceChildren();
      setStatus("Choose a source example, then extract its still for review.");
      return;
    }
    image.hidden = false;
    canvas.hidden = false;
    saveButton.disabled = false;
    verifyButton.disabled = false;
    emptyButton.disabled = false;
    image.onload = draw;
    image.src = `${frame.image_url}?digest=${encodeURIComponent(frame.frame_sha256)}`;
    renderBoxes();
    setStatus(`Frame at ${frame.time_pts.toFixed(3)} seconds · session ${frame.session} · ${frame.width} × ${frame.height} pixels · ${frame.status === "verified" ? "reviewed" : "needs review"}.`);
  }

  async function loadExamples(op, token, selectionToken = selectionSequence) {
    const [pending, verified] = await Promise.all([
      api(`/api/operations/${op}/learning-examples?status=candidate`),
      api(`/api/operations/${op}/learning-examples?status=verified`)
    ]);
    if (token !== sequence || !activeSelection(op, selectionToken)) return;
    const selectedId = exampleSelect.value;
    examples = [...(pending.examples || []), ...(verified.examples || [])]
      .filter(item => item.recording_id)
      .sort((a, b) => a.time_pts - b.time_pts || a.id.localeCompare(b.id));
    exampleSelect.replaceChildren(el("option", "Choose a source example", { value: "" }));
    examples.forEach(item => {
      const option = el("option", `${item.polarity === "negative" ? "Negative" : "Example"} · ${item.source_label} · ${Number(item.time_pts).toFixed(3)}s · ${item.status}`, { value: item.id });
      exampleSelect.append(option);
    });
    if (examples.some(item => item.id === selectedId)) exampleSelect.value = selectedId;
    exampleSelect.disabled = !examples.length;
    extractButton.disabled = !examples.length;
    if (!examples.length) setStatus("No recording-linked examples yet. Add or capture one in the review queue first.");
  }

  async function loadOperation(nextOperationId) {
    const op = nextOperationId || null;
    operationId = op;
    const token = ++sequence;
    const selectionToken = ++selectionSequence;
    frame = null;
    section.hidden = !op;
    setError("");
    if (!op) return;
    exampleSelect.replaceChildren(el("option", "Loading examples…", { value: "" }));
    setFrame(null);
    try {
      await loadExamples(op, token);
      const response = await api(`/api/operations/${op}/training-frames`);
      if (token !== sequence || !activeSelection(op, selectionToken)) return;
      if (response.frames?.length) {
        const selected = exampleSelect.value || response.frames[0].example_id;
        const optionExists = [...exampleSelect.options].some(option => option.value === selected);
        if (optionExists) {
          exampleSelect.value = selected;
          const existing = response.frames.find(item => item.example_id === selected);
          if (existing) setFrame(existing);
        }
      }
    } catch (problem) {
      if (token === sequence) setError(problem.message || "Could not load training frames.");
    }
  }

  exampleSelect.addEventListener("change", () => {
    ++selectionSequence;
    const selected = examples.find(item => item.id === exampleSelect.value);
    setFrame(null);
    if (selected) setStatus(`${selected.source_label} · ${Number(selected.time_pts).toFixed(3)} seconds · recording ${selected.recording_sha256.slice(0, 12)}…`);
  });

  extractButton.addEventListener("click", async () => {
    const op = operationId;
    const operationToken = sequence;
    const selectionToken = selectionSequence;
    const selectedId = exampleSelect.value;
    if (!op || !selectedId) return;
    setError("");
    extractButton.disabled = true;
    try {
      const result = await api(`/api/operations/${op}/training-frames`, {
        method: "POST", json: { example_id: selectedId }
      });
      if (!activeSelection(op, selectionToken)) return;
      setFrame(result.frame);
      setStatus(result.created ? "Source frame extracted and saved privately." : "Loaded the saved frame for this example.");
    } catch (problem) {
      if (activeSelection(op, selectionToken)) setError(problem.message || "Could not extract this source frame.");
    } finally {
      if (active(op) && operationToken === sequence) extractButton.disabled = !examples.length;
    }
  });

  function pointerPoint(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)) };
  }

  canvas.addEventListener("pointerdown", event => {
    if (!frame || frame.status === "rejected" || !canvas.width) return;
    canvas.setPointerCapture(event.pointerId);
    startPoint = pointerPoint(event);
    draftBox = { label: labelInput.value.trim(), x: startPoint.x, y: startPoint.y, width: 0, height: 0 };
    draw();
  });
  canvas.addEventListener("pointermove", event => {
    if (!startPoint || !draftBox) return;
    const point = pointerPoint(event);
    const x = Math.min(startPoint.x, point.x);
    const y = Math.min(startPoint.y, point.y);
    draftBox = { label: labelInput.value.trim(), x, y, width: Math.abs(point.x - startPoint.x), height: Math.abs(point.y - startPoint.y) };
    draw();
  });
  canvas.addEventListener("pointerup", () => {
    if (!startPoint || !draftBox) return;
    startPoint = null;
    const completed = draftBox;
    draftBox = null;
    if (!completed.label || completed.width <= 0 || completed.height <= 0) {
      setError("Choose a label and draw a box with non-zero width and height.");
      draw();
      return;
    }
    frame.boxes.push(completed);
    renderBoxes();
    setError("");
  });

  saveButton.addEventListener("click", async () => {
    const op = operationId;
    const selectionToken = selectionSequence;
    if (!active(op) || !frame) return;
    saveButton.disabled = true;
    setError("");
    try {
      const response = await api(`/api/operation-training-frames/${frame.id}/annotations`, {
        method: "POST", json: { boxes: frame.boxes }
      });
      if (!activeSelection(op, selectionToken)) return;
      setFrame(response.frame);
      setStatus("Boxes saved. A reviewer must verify this frame before it can be used for training.");
    } catch (problem) { if (activeSelection(op, selectionToken)) setError(problem.message || "Could not save these boxes."); }
    finally { if (activeSelection(op, selectionToken)) saveButton.disabled = !frame; }
  });

  verifyButton.addEventListener("click", async () => {
    const op = operationId;
    const selectionToken = selectionSequence;
    if (!active(op) || !frame) return;
    verifyButton.disabled = true;
    setError("");
    try {
      const saved = await api(`/api/operation-training-frames/${frame.id}/annotations`, {
        method: "POST", json: { boxes: frame.boxes }
      });
      if (!activeSelection(op, selectionToken)) return;
      frame = saved.frame;
      const response = await api(`/api/operation-training-frames/${frame.id}/review`, {
        method: "POST", json: { status: "verified" }
      });
      if (!activeSelection(op, selectionToken)) return;
      setFrame(response.frame);
      setStatus("Frame and boxes verified. They are now eligible for frozen training data.");
      await loadExamples(op, sequence);
    } catch (problem) { if (activeSelection(op, selectionToken)) setError(problem.message || "Could not verify this frame."); }
    finally { if (activeSelection(op, selectionToken)) verifyButton.disabled = !frame; }
  });

  emptyButton.addEventListener("click", async () => {
    const op = operationId;
    const selectionToken = selectionSequence;
    if (!active(op) || !frame) return;
    if (frame.boxes.length) {
      setError("Remove the boxes first. Only then can you confirm this frame is empty.");
      return;
    }
    emptyButton.disabled = true;
    setError("");
    try {
      const response = await api(`/api/operation-training-frames/${frame.id}/review`, {
        method: "POST", json: { status: "verified", verified_empty: true }
      });
      if (!activeSelection(op, selectionToken)) return;
      setFrame(response.frame);
      setStatus("Reviewed empty. This explicit negative frame can be included in training.");
      await loadExamples(op, sequence);
    } catch (problem) { if (activeSelection(op, selectionToken)) setError(problem.message || "Could not confirm this frame is empty."); }
    finally { if (activeSelection(op, selectionToken)) emptyButton.disabled = !frame; }
  });

  document.addEventListener("athena:draft-shown", event => loadOperation(event.detail?.operation_id));
  document.addEventListener("athena:draft-updated", event => loadOperation(event.detail?.operation_id));
})();