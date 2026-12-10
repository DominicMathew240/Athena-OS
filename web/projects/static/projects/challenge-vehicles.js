/* Challenge 02: Safer Urban Mobility & Incident Detection
 *
 * 4-step workflow -> isometric dithered junction scene -> incident detection HUD.
 * All data is synthetic. Three simulation stages: Monitor -> Detect -> Coordinate.
 */
(() => {

  function ensureCvSceneSvg() {
    let scene = document.getElementById('cv-scene');
    if (scene) return scene;
    const host = document.getElementById('cv-scene-host');
    if (!host) return null;
    scene = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    scene.setAttribute('id', 'cv-scene');
    scene.setAttribute('viewBox', '0 0 800 560');
    scene.setAttribute('class', 'mt-2 h-auto w-full max-w-full');
    scene.setAttribute('role', 'img');
    scene.setAttribute('aria-label', host.getAttribute('aria-label') || 'Isometric city junction');
    scene.setAttribute('data-testid', 'cv-isometric-scene');
    host.appendChild(scene);
    return scene;
  }
  ensureCvSceneSvg();

  const form = document.querySelector('#cv-wizard');
  const msg = document.querySelector('#cv-message');
  const panels = [...document.querySelectorAll('[data-panel]')];
  const stepBtns = [...document.querySelectorAll('[data-step]')];
  const sceneEl = ensureCvSceneSvg();
  const sceneTagEl = document.getElementById('cv-scenetag');
  const sceneKeyEl = document.getElementById('cv-scene-key');
  const simEl = document.getElementById('cv-sim');
  const readingsEl = document.getElementById('cv-readings');
  const timelineEl = document.getElementById('cv-timeline');
  const jsonEl = document.getElementById('cv-json');
  const jsonMetaEl = document.getElementById('cv-jsonmeta');
  const reviewSummaryEl = document.getElementById('cv-review-summary');
  const hudDashboardEl = document.getElementById('cv-hud-dashboard');
  const hudStatusEl = document.getElementById('cv-hud-status');
  const hudSubtitleEl = document.getElementById('cv-hud-subtitle');
  const hudDescEl = document.getElementById('cv-hud-description');
  const hudSummaryEl = document.getElementById('cv-hud-summary');
  const hudClockEl = document.getElementById('cv-hud-clock');
  const camCanvas = document.getElementById('cv-camera-canvas');
  const camCtx = camCanvas ? camCanvas.getContext('2d') : null;
  const camLabelEl = document.getElementById('cv-cam-label');
  const camTsEl = document.getElementById('cv-cam-ts');
  const gaugeSpeedEl = document.getElementById('cv-gauge-speed');
  const gaugeSpeedBarEl = document.getElementById('cv-gauge-speed-bar');
  const gaugeQueueEl = document.getElementById('cv-gauge-queue');
  const queueBarsEl = document.getElementById('cv-queue-bars');
  const alertLogEl = document.getElementById('cv-alert-log');

  /* ---------- data model ---------- */
  const ISSUES = [
    ['speeding', 'Speeding'],
    ['wrong_way', 'Wrong-way movement'],
    ['obstructed', 'Obstructed access'],
    ['queue_buildup', 'Queue buildup'],
    ['stalled', 'Stalled vehicle'],
  ];
  const EVIDENCE = [
    ['edge_snapshot', '5G edge snapshot'],
    ['telemetry', 'Timestamped telemetry'],
    ['camera_clip', 'Camera clip (before/during)'],
    ['speed_trace', 'Speed trace'],
    ['queue_count', 'Queue count log'],
    ['trajectory', 'Vehicle trajectory'],
  ];
  const GUARDS = [
    ['cycle_compare', 'Compare consecutive signal cycles'],
    ['dwell_duration', 'Dwell duration check'],
    ['stale_flag', 'Stale-data flagging'],
    ['human_confirm', 'Human confirmation before advisory'],
    ['crosswalk_check', 'Pedestrian crossing clear-check'],
  ];
  const RESPONSE = [
    ['location_alert', 'Location-specific alert'],
    ['diversion', 'Suggested diversion route'],
    ['marshal_dispatch', 'Ground marshal dispatch'],
    ['pedestrian_hold', 'Pedestrian crossing hold'],
    ['emergency_clear', 'Emergency access keep-clear'],
    ['timeline_update', 'Incident timeline update'],
  ];

  const TITLES = ['1 · Detect issue', '2 · Verify evidence', '3 · Guard false alarms', '4 · Coordinate response', '5 · Generate HUD'];

  const S = {
    issues: new Set(),
    evidence: new Set(),
    guards: new Set(),
    response: new Set(),
    sim: 0,      /* 0=monitor, 1=detect, 2=coordinate */
    hudGenerated: false,
  };

  let step = 0;

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const say = (t) => { msg.textContent = t; };
  const chipHTML = (set, key, label) => `<button type="button" class="cv-chip" aria-pressed="${S[set].has(key)}" data-set="${set}" data-key="${esc(key)}">${esc(label)}</button>`;

  /* ---------- isometric junction scene ----------
   * Coordinate system: isometric projection with origin at center.
   * Junction is a 4-way intersection: North/South approach, East/West approach,
   * pedestrian crossing on the south side, building entrance on the east side.
   */
  const CX = 400, CY = 260;
  const U = 28;  /* horizontal unit */
  const V = 14;  /* vertical unit (half of U for 2:1 isometric) */
  const Z = 20;  /* height unit */
  const P = (x, y, z = 0) => [CX + (x - y) * U, CY + (x + y) * V - z * Z];
  const pts = (a) => a.map((p) => p.join(',')).join(' ');
  const poly = (a, c) => `<polygon points="${pts(a)}" class="${c}"/>`;

  function box(x, y, z, dx, dy, dz, cls = '') {
    const t = [P(x, y, z + dz), P(x + dx, y, z + dz), P(x + dx, y + dy, z + dz), P(x, y + dy, z + dz)];
    const l = [P(x, y + dy, z), P(x + dx, y + dy, z), P(x + dx, y + dy, z + dz), P(x, y + dy, z + dz)];
    const r = [P(x + dx, y, z), P(x + dx, y + dy, z), P(x + dx, y + dy, z + dz), P(x + dx, y, z + dz)];
    return `<g class="${cls}">${poly(l, 'l')}${poly(r, 'r')}${poly(t, 't')}</g>`;
  }

  function vehicle(x, y, z, dir, id, type = 'normal') {
    /* Small isometric vehicle: 1.2 x 0.7 x 0.5 box */
    const dx = dir === 'ns' ? 0.7 : 1.2;
    const dy = dir === 'ns' ? 1.2 : 0.7;
    const cls = `vehicle vehicle-${type}`;
    const body = box(x, y, z, dx, dy, 0.5, cls);
    /* Windshield: lighter top stripe */
    const [wx, wy] = P(x + dx / 2, y + dy / 2, z + 0.5);
    const glass = `<rect x="${wx - 5}" y="${wy - 3}" width="10" height="6" rx="1.5" fill="var(--cv-dark)" opacity=".6" class="body"/>`;
    return `<g data-vid="${id}" class="${cls}">${body}${glass}</g>`;
  }

  function buildScene() {
    let o = '';

    /* Ground plane */
    o += `<polygon points="${pts([P(-6, -6, -0.3), P(6, -6, -0.3), P(6, 6, -0.3), P(-6, 6, -0.3)])}" fill="var(--cv-floor)" opacity=".4"/>`;

    /* Grid lines on ground */
    for (let i = -5; i <= 5; i++) {
      o += `<line x1="${P(i, -5)[0]}" y1="${P(i, -5)[1]}" x2="${P(i, 5)[0]}" y2="${P(i, 5)[1]}" stroke="var(--cv-grid)" opacity=".3"/>`;
      o += `<line x1="${P(-5, i)[0]}" y1="${P(-5, i)[1]}" x2="${P(5, i)[0]}" y2="${P(5, i)[1]}" stroke="var(--cv-grid)" opacity=".3"/>`;
    }

    /* Road surface — junction cross */
    /* North-South road segment */
    o += `<polygon points="${pts([P(-1.2, -5), P(1.2, -5), P(1.2, 5), P(-1.2, 5)])}" class="road-surface"/>`;
    o += `<polygon points="${pts([P(-5, -1.2), P(5, -1.2), P(5, 1.2), P(-5, 1.2)])}" class="road-surface"/>`;

    /* Junction center — slightly darker */
    o += `<polygon points="${pts([P(-1.2, -1.2), P(1.2, -1.2), P(1.2, 1.2), P(-1.2, 1.2)])}" class="road-dark"/>`;

    /* Lane markings — dashed yellow centre lines on approaches */
    o += `<polyline points="${pts([P(0, -5), P(0, -1.4)])}" class="lane-line"/>`;
    o += `<polyline points="${pts([P(0, 1.4), P(0, 5)])}" class="lane-line"/>`;
    o += `<polyline points="${pts([P(-5, 0), P(-1.4, 0)])}" class="lane-line"/>`;
    o += `<polyline points="${pts([P(1.4, 0), P(5, 0)])}" class="lane-line"/>`;

    /* Pedestrian crossing — south side, zebra stripes */
    for (let i = 0; i < 5; i++) {
      const sx = -1.0 + i * 0.5;
      o += `<polygon points="${pts([P(sx, 2.2), P(sx + 0.3, 2.2), P(sx + 0.3, 2.8), P(sx, 2.8)])}" class="crosswalk-stripe"/>`;
    }

    /* Building on east side (building entrance) */
    const bld = box(3.5, -2, 0, 2, 4, 2.5, 'building')
      + `<polygon points="${pts([P(4.2, -2, 0), P(4.8, -2, 0), P(4.8, -2, 1.8), P(4.2, -2, 1.8)])}" fill="var(--cv-dark)"/>`; /* entrance door */
    o += `<g class="zone" id="cv-building">${bld}</g>`;

    /* Corner brackets — HUD frame aesthetic */
    o += ['M14 44V14H44', 'M756 14H786V44', 'M14 516V546H44', 'M786 516V546H756']
      .map((d) => `<path d="${d}" fill="none" stroke="var(--c-text-2)" stroke-width="2" opacity=".4"/>`).join('');

    /* Stage label */
    o += `<text id="cv-hudtag" x="400" y="548" text-anchor="middle" font-size="11" fill="var(--c-text-3)"></text>`;

    /* Vehicle groups — populated by updateScene */
    o += `<g id="cv-vehicles"></g>`;
    /* Alert overlay group */
    o += `<g id="cv-alerts"></g>`;
    /* Callout labels */
    o += `<g id="cv-callouts"></g>`;

    sceneEl.innerHTML = o;
  }

  function callout(n, label, point, anchor, color) {
    const [a, b] = P(...point);
    const [tx, ty] = anchor;
    return `<g class="zone"><polyline points="${a},${b} ${tx},${ty} ${tx + (tx > 400 ? 14 : -14)},${ty}" fill="none" stroke="${color}" stroke-width="1.5"/><circle cx="${a}" cy="${b}" r="3" fill="${color}"/><text x="${tx + (tx > 400 ? 18 : -18)}" y="${ty + 5}" text-anchor="${tx > 400 ? 'start' : 'end'}" font-size="12" font-weight="700" fill="${color}">${n} ${label}</text></g>`;
  }

  function updateScene() {
    const stage = S.sim;
    /* 0 = Monitor (normal), 1 = Detect (incident), 2 = Coordinate (response) */

    /* Vehicles */
    const vg = document.getElementById('cv-vehicles');
    let vh = '';

    /* North approach vehicles — 3 in normal, queue builds in detect */
    const northCount = stage === 0 ? 2 : stage === 1 ? 6 : 4;
    for (let i = 0; i < northCount; i++) {
      const y = -4.5 + i * 0.9;
      const type = stage === 1 && i === 2 ? 'stalled' : 'normal';
      vh += vehicle(-0.4, y, 0, 'ns', `n${i}`, type);
    }

    /* South approach — 1 vehicle, wrong-way in detect stage */
    if (stage >= 1) {
      vh += vehicle(0.4, 3.5, 0, 'ns', 's0', 'wrong');
    } else {
      vh += vehicle(0.4, 3.5, 0, 'ns', 's0', 'south');
    }

    /* East approach — 1 normal vehicle (except coordinate: diverted) */
    if (stage !== 2) {
      vh += vehicle(3.5, -0.4, 0, 'ew', 'e0', 'normal');
    }

    /* West approach — 1 normal vehicle */
    if (stage === 0) {
      vh += vehicle(-4.5, 0.4, 0, 'ew', 'w0', 'normal');
    }

    vg.innerHTML = vh;

    /* Traffic flow indicators on approaches */
    const flowEl = vg;
    if (stage === 0) {
      /* Normal flow on all approaches */
      flowEl.insertAdjacentHTML('beforeend',
        `<polyline points="${pts([P(0, -5), P(0, -1.5)])}" class="traffic-flow" stroke="var(--cv-vehicle-n)" fill="none" opacity=".5"/>`
        + `<polyline points="${pts([P(-5, 0), P(-1.5, 0)])}" class="traffic-flow" stroke="var(--cv-vehicle-n)" fill="none" opacity=".5"/>`);
    }

    /* Alert overlays */
    const ag = document.getElementById('cv-alerts');
    if (stage === 1) {
      /* Pulse on stalled vehicle position */
      const [px, py] = P(-0.4, -4.5 + 2 * 0.9, 0.5);
      ag.innerHTML = `<circle cx="${px}" cy="${py}" r="20" fill="var(--cv-vehicle-stalled)" class="alert-pulse" opacity=".4"/>`
        + `<circle cx="${px}" cy="${py}" r="8" fill="none" stroke="var(--cv-vehicle-stalled)" stroke-width="2"/>`;
    } else if (stage === 2) {
      /* Diversion arrow */
      ag.innerHTML = `<g opacity=".6"><polyline points="${pts([P(3, 0), P(4.5, -1.5), P(5.5, -2.5)])}" fill="none" stroke="var(--c-accent)" stroke-width="3" stroke-dasharray="6 4"/><polygon points="${pts([P(5.5, -2.5), P(5, -3), P(5.8, -2)])}" fill="var(--c-accent)"/></g>`;
    } else {
      ag.innerHTML = '';
    }

    /* Callouts */
    const cg = document.getElementById('cv-callouts');
    if (stage === 0) {
      cg.innerHTML = callout('01', 'APPROACH', [-0.4, -4.5, 0.3], [150, 100], 'var(--c-accent)')
        + callout('02', 'JUNCTION', [0, 0, 0.3], [690, 180], 'var(--c-accent)')
        + callout('03', 'CROSSING', [0, 2.5, 0.1], [150, 420], 'var(--c-accent)');
    } else if (stage === 1) {
      cg.innerHTML = callout('01', 'SPEED 9 km/h', [-0.4, -2.7, 0.5], [150, 100], 'var(--cv-vehicle-stalled)')
        + callout('02', '6 QUEUED', [0, -3.6, 0.3], [690, 100], 'var(--cv-vehicle-stalled)')
        + callout('03', 'OBSTRUCTED', [0.4, 3.5, 0.3], [690, 420], 'var(--cv-vehicle-wrong)');
    } else {
      cg.innerHTML = callout('01', 'DIVERTED', [3, 0, 0.3], [690, 200], 'var(--c-accent)')
        + callout('02', 'MARSHAL', [4.2, -2, 1.8], [150, 100], 'var(--c-ok)')
        + callout('03', 'LANE REOPEN', [0, 0, 0.3], [690, 420], 'var(--c-ok)');
    }

    /* HUD tag */
    const hudtag = document.getElementById('cv-hudtag');
    const tags = [
      '· MONITOR · 31 km/h · all lanes clear',
      '· INCIDENT · speed 9 km/h · 6 queued · obstructed access',
      '· COORDINATE · diversion active · marshal dispatched · lane reopening',
    ];
    hudtag.textContent = tags[stage];

    sceneTagEl.textContent = `Scene · stage ${stage + 1}/3 · ${['Monitor', 'Detect', 'Coordinate'][stage]}`;

    /* Simulation buttons */
    simEl.innerHTML = ['Monitor', 'Detect', 'Coordinate'].map((t, k) =>
      `<button type="button" data-sim="${k}" aria-pressed="${k === S.sim}" class="cv-sim-btn ${k === S.sim ? 'active' : ''}" data-testid="cv-sim-${k}">${esc(t)}</button>`
    ).join('');

    /* Scene key */
    const keys = stage === 0 ? [
      ['01 Approach', '31 km/h · sample window', false],
      ['02 Junction', 'All lanes available', false],
      ['03 Crossing', 'Crossing stays clear', false],
    ] : stage === 1 ? [
      ['01 Approach', 'Speed drops to 9 km/h', true],
      ['02 Junction', '6 queued vehicles', true],
      ['03 Crossing', 'Obstructed access lane', true],
    ] : [
      ['01 Diversion', 'North -> east access', false],
      ['02 Marshal', 'Dispatched on-site', false],
      ['03 Lane', 'Reopening once safe', false],
    ];
    sceneKeyEl.innerHTML = keys.map((k) =>
      `<div class="cv-key-tile ${k[2] ? 'alert' : 'clear'}"><small class="block font-mono text-xs uppercase tracking-wider text-a-muted">${esc(k[0])}</small><b class="font-mono text-xs text-a-text">${esc(k[1])}</b></div>`
    ).join('');

    /* Readings */
    const j = () => Math.random() - 0.5;
    const speed = [31, 9, 22][stage];
    const queue = [0, 6, 2][stage];
    const lanes = [4, 2, 3][stage];
    const crossClear = stage !== 1;
    const latency = [45, 120, 80][stage];
    const cards = [
      ['Approach speed', `${(speed + j() * 0.5).toFixed(0)} km/h`, speed < 15, 'var(--cv-vehicle-stalled)'],
      ['Queued vehicles', `${queue + (j() > 0 ? 1 : 0)}`, queue >= 5, 'var(--cv-vehicle-stalled)'],
      ['Lanes available', `${lanes}`, lanes < 3, lanes < 3 ? 'var(--cv-vehicle-stalled)' : 'var(--c-ok)'],
      ['Crossing clear', crossClear ? 'Yes' : 'No', !crossClear, !crossClear ? 'var(--cv-vehicle-wrong)' : 'var(--c-ok)'],
      ['Detection latency', `${latency} ms`, false, 'var(--c-accent)'],
      ['5G edge snapshot', stage === 1 ? 'Captured' : 'Standby', stage === 1, stage === 1 ? 'var(--cv-vehicle-stalled)' : 'var(--c-text-3)'],
    ];
    readingsEl.innerHTML = cards.map((c) =>
      `<div class="cv-reading-tile ${c[2] ? 'border-a-warn-line bg-a-warn-soft' : 'border-a-line bg-a-bg'}"><small class="block font-mono text-xs uppercase tracking-wider text-a-muted">${esc(c[0])}</small><b class="font-mono text-sm tabular-nums" style="color:${c[3]}">${esc(c[1])}</b></div>`
    ).join('');

    /* Timeline */
    updateTimeline(stage);

    /* HUD status */
    if (S.hudGenerated && hudStatusEl) {
      const statuses = [
        ['All clear', 'var(--c-ok)'],
        ['Incident detected', 'var(--c-warn)'],
        ['Response coordinated', 'var(--c-accent)'],
      ];
      hudStatusEl.textContent = statuses[stage][0];
      hudStatusEl.style.color = statuses[stage][1];
      /* Add alert on stage transition */
      if (stage === 1) {
        addAlert('INCIDENT: Speed dropped to 9 km/h — 6 vehicles queued');
      } else if (stage === 2) {
        addAlert('RESPONSE: Diversion routed — marshal dispatched');
      } else if (stage === 0) {
        addAlert('MONITOR: Baseline restored — all lanes clear');
      }
    }
  }

  function updateTimeline(stage) {
    const entries = [
      { t: 'T+00:00', stage: 'monitor', text: 'Baseline established · approach averages 31 km/h, lanes clear, queues clear after each signal cycle.' },
      { t: 'T+00:45', stage: 'monitor', text: 'Operator keeps reference baseline and verifies sensor timestamps before flagging a slowdown.' },
      { t: 'T+01:12', stage: 'detect', text: 'Speed drops to 9 km/h with 6 queued vehicles and obstructed access lane confirmed in 5G edge snapshot.' },
      { t: 'T+01:13', stage: 'detect', text: 'Location-specific alert raised with supporting evidence, speed trace, and urgency level for security teams.' },
      { t: 'T+02:30', stage: 'coordinate', text: 'Security and traffic teams redirect approaching vehicles before the blocked zone; pedestrian crossings kept clear.' },
      { t: 'T+04:15', stage: 'coordinate', text: 'Ground marshals confirm clearance on-site, update incident timeline, and reopen the lane once safe.' },
      { t: 'T+05:00', stage: 'resolve', text: 'False-alarm guard verified: routine drop-off replay did not trigger alert; stale signal flagged and held for confirmation.' },
    ];
    /* Show entries up to the current stage */
    const stageOrder = { monitor: 0, detect: 1, coordinate: 2, resolve: 2 };
    const visible = entries.filter((e) => stageOrder[e.stage] <= stage);
    /* Always show the false-alarm guard entry in coordinate stage */
    if (stage === 2 && !visible.some((e) => e.stage === 'resolve')) {
      visible.push(entries[6]);
    }
    timelineEl.innerHTML = visible.map((e) =>
      `<div class="cv-tl-entry"><span class="cv-tl-time">${esc(e.t)}</span><div class="cv-tl-body"><span class="cv-tl-stage ${e.stage}">${esc(e.stage)}</span>${esc(e.text)}</div></div>`
    ).join('');
  }

  /* ---------- chip selectors ---------- */
  function renderChips() {
    document.getElementById('cv-chip-issues').innerHTML = ISSUES.map((a) => chipHTML('issues', a[0], a[1])).join('');
    document.getElementById('cv-chip-evidence').innerHTML = EVIDENCE.map((a) => chipHTML('evidence', a[0], a[1])).join('');
    document.getElementById('cv-chip-guards').innerHTML = GUARDS.map((a) => chipHTML('guards', a[0], a[1])).join('');
    document.getElementById('cv-chip-response').innerHTML = RESPONSE.map((a) => chipHTML('response', a[0], a[1])).join('');
  }

  /* ---------- review summary ---------- */
  function missingItems() {
    const f = form.elements;
    const m = [];
    if (!S.issues.size && !f.location.value.trim()) m.push('safety issue');
    if (!S.evidence.size && !f.evidence_desc.value.trim()) m.push('evidence');
    if (!S.guards.size && !f.exclusions.value.trim()) m.push('false-alarm guard');
    if (!S.response.size && !f.diversion.value.trim()) m.push('response plan');
    return m;
  }

  function renderReview() {
    const f = form.elements;
    const miss = missingItems();
    reviewSummaryEl.innerHTML = `
      <ul class="space-y-1 text-sm text-a-text">
        <li><b>${esc(f.location.value || '—')}</b> · ${S.issues.size} issue type(s) selected</li>
        <li>${S.evidence.size} evidence type(s) · ${S.guards.size} false-alarm guard(s)</li>
        <li>${S.response.size} response action(s) · responder: ${esc(f.responder.value || '—')}</li>
      </ul>
      ${miss.length
        ? `<p class="rounded-xl border border-a-warn-line bg-a-warn-soft p-3 text-sm text-a-warn">Not yet filled: ${esc(miss.join(', '))}.</p>`
        : '<p class="rounded-xl border border-a-line bg-a-accent-soft p-3 text-sm text-a-accent">Context is complete. Use Monitor / Detect / Coordinate to watch the HUD respond.</p>'}`;
  }

  /* ---------- live HUD data simulation ---------- */
  let hudTickId = null;
  let camView = 0; /* 0=North, 1=Junction, 2=Crossing */
  const CAM_NAMES = ['North approach', 'Junction center', 'Pedestrian crossing'];
  let alertLog = [];

  function renderCamera() {
    if (!camCtx) return;
    const w = camCanvas.width;
    const h = camCanvas.height;
    const stage = S.sim;

    /* Background: dark road surface */
    camCtx.fillStyle = '#0d1117';
    camCtx.fillRect(0, 0, w, h);

    /* Road surface gradient */
    const grad = camCtx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, '#1a1f28');
    grad.addColorStop(1, '#12161e');
    camCtx.fillStyle = grad;
    camCtx.fillRect(0, 0, w, h);

    /* Road lanes depending on camera view */
    if (camView === 0) {
      /* North approach: perspective road */
      camCtx.fillStyle = '#2a3040';
      camCtx.beginPath();
      camCtx.moveTo(w * 0.3, h);
      camCtx.lineTo(w * 0.45, h * 0.3);
      camCtx.lineTo(w * 0.55, h * 0.3);
      camCtx.lineTo(w * 0.7, h);
      camCtx.fill();
      /* Lane markings */
      camCtx.strokeStyle = '#fbbf24';
      camCtx.lineWidth = 1.5;
      camCtx.setLineDash([8, 6]);
      camCtx.beginPath();
      camCtx.moveTo(w * 0.5, h);
      camCtx.lineTo(w * 0.5, h * 0.3);
      camCtx.stroke();
      camCtx.setLineDash([]);
    } else if (camView === 1) {
      /* Junction center: top-down cross */
      camCtx.fillStyle = '#2a3040';
      camCtx.fillRect(w * 0.3, 0, w * 0.4, h);
      camCtx.fillRect(0, h * 0.3, w, h * 0.4);
      /* Lane markings */
      camCtx.strokeStyle = '#fbbf24';
      camCtx.lineWidth = 1;
      camCtx.setLineDash([6, 5]);
      camCtx.beginPath();
      camCtx.moveTo(w * 0.5, 0); camCtx.lineTo(w * 0.5, h);
      camCtx.moveTo(0, h * 0.5); camCtx.lineTo(w, h * 0.5);
      camCtx.stroke();
      camCtx.setLineDash([]);
    } else {
      /* Crossing: zebra stripes */
      camCtx.fillStyle = '#2a3040';
      camCtx.fillRect(0, h * 0.35, w, h * 0.3);
      camCtx.fillStyle = 'rgba(217,217,222,0.7)';
      for (let i = 0; i < 6; i++) {
        camCtx.fillRect(w * 0.1 + i * (w * 0.12), h * 0.38, w * 0.08, h * 0.24);
      }
    }

    /* Draw vehicles as rectangles */
    const speed = [31, 9, 22][stage];
    const queueCount = [0, 6, 2][stage];
    const t = Date.now() / 1000;

    if (camView === 0) {
      /* North approach: vehicles coming toward camera */
      for (let i = 0; i < Math.min(queueCount + 1, 5); i++) {
        const vy = h * 0.85 - i * (h * 0.12) - (speed > 15 ? (t * speed * 3) % (h * 0.15) : 0);
        const vw = w * 0.08 + i * 2;
        const vh = vw * 0.7;
        const vx = w * 0.42 + (i % 2 === 0 ? 0 : w * 0.08);
        camCtx.fillStyle = stage === 1 && i === 2 ? '#f59e4c' : '#38bdf8';
        camCtx.fillRect(vx, vy - vh, vw, vh);
        /* Windshield */
        camCtx.fillStyle = 'rgba(0,0,0,0.5)';
        camCtx.fillRect(vx + 2, vy - vh + 2, vw - 4, vh * 0.3);
      }
    } else if (camView === 1) {
      /* Junction center: top-down vehicles */
      for (let i = 0; i < queueCount; i++) {
        const vx = w * 0.35 + (i % 2) * (w * 0.08);
        const vy = h * 0.1 + i * (h * 0.06);
        camCtx.fillStyle = stage === 1 && i === 2 ? '#f59e4c' : '#38bdf8';
        camCtx.fillRect(vx, vy, w * 0.06, h * 0.04);
      }
      if (stage >= 1) {
        camCtx.fillStyle = '#f87171';
        camCtx.fillRect(w * 0.55, h * 0.65, w * 0.06, h * 0.04);
      }
    } else {
      /* Crossing: vehicles near crosswalk */
      if (speed < 15) {
        camCtx.fillStyle = '#f59e4c';
        camCtx.fillRect(w * 0.2, h * 0.6, w * 0.1, h * 0.08);
      } else {
        camCtx.fillStyle = '#38bdf8';
        const px = (t * speed * 5) % (w * 1.2) - w * 0.1;
        camCtx.fillRect(px, h * 0.6, w * 0.1, h * 0.08);
      }
    }

    /* Overlay: timestamp + label */
    camCtx.fillStyle = 'rgba(0,0,0,0.55)';
    camCtx.fillRect(8, 8, 120, 18);
    camCtx.fillStyle = 'rgba(255,255,255,0.75)';
    camCtx.font = '11px monospace';
    const now = new Date();
    const ts = now.toISOString().slice(11, 19);
    camCtx.fillText(`CAM-0${camView + 1} ${ts}`, 12, 21);

    /* Alert overlay in detect stage */
    if (stage === 1) {
      camCtx.fillStyle = 'rgba(245,158,76,0.85)';
      camCtx.fillRect(w - 80, 8, 72, 18);
      camCtx.fillStyle = '#1a1f28';
      camCtx.font = 'bold 11px monospace';
      camCtx.fillText('! ALERT', w - 75, 21);
    }

    /* Timestamp below canvas */
    if (camTsEl) camTsEl.textContent = ts;
    if (camLabelEl) {
      const latency = [45, 120, 80][stage];
      camLabelEl.textContent = `5G edge · 1080p · ${latency}ms latency · ${CAM_NAMES[camView]}`;
    }
  }

  function renderQueueBars(count) {
    if (!queueBarsEl) return;
    const max = 8;
    let html = '';
    for (let i = 0; i < max; i++) {
      let cls = 'cv-queue-bar';
      if (i < count) {
        cls += count >= 5 ? ' danger' : ' active';
      }
      html += `<div class="${cls}"></div>`;
    }
    queueBarsEl.innerHTML = html;
  }

  function addAlert(text) {
    const ts = new Date().toTimeString().slice(0, 8);
    alertLog.unshift(`[${ts}] ${text}`);
    if (alertLog.length > 5) alertLog.pop();
    if (alertLogEl) {
      alertLogEl.innerHTML = alertLog.map((a) => `<li>${esc(a)}</li>`).join('');
    }
  }

  function hudTick() {
    const stage = S.sim;
    const j = () => Math.random() - 0.5;

    /* Speed */
    const speed = [31, 9, 22][stage];
    const speedDisp = Math.max(0, speed + Math.round(j() * 1.5));
    if (gaugeSpeedEl) gaugeSpeedEl.textContent = speedDisp;
    if (gaugeSpeedBarEl) {
      const pct = Math.min(100, (speedDisp / 40) * 100);
      gaugeSpeedBarEl.style.width = pct + '%';
      gaugeSpeedBarEl.style.background = speedDisp < 15 ? 'var(--c-warn)' : speedDisp < 25 ? 'var(--c-accent)' : 'var(--c-ok)';
    }

    /* Queue */
    const queue = [0, 6, 2][stage];
    const queueDisp = Math.max(0, queue + (j() > 0 ? 1 : 0));
    if (gaugeQueueEl) {
      gaugeQueueEl.textContent = queueDisp;
      gaugeQueueEl.style.color = queueDisp >= 5 ? 'var(--c-warn)' : 'var(--c-text)';
    }
    renderQueueBars(queueDisp);

    /* Clock */
    if (hudClockEl) hudClockEl.textContent = new Date().toTimeString().slice(0, 8);

    /* Camera */
    renderCamera();

    /* Occasional alerts */
    if (stage === 1 && Math.random() < 0.25) {
      addAlert(`Speed ${speedDisp} km/h detected on north approach`);
    } else if (stage === 2 && Math.random() < 0.15) {
      addAlert(`Diversion active — marshal dispatched to site`);
    }
  }

  function startHudTick() {
    if (hudTickId) return;
    hudTick();
    hudTickId = setInterval(hudTick, 800);
  }

  function stopHudTick() {
    if (hudTickId) {
      clearInterval(hudTickId);
      hudTickId = null;
    }
  }

  function showHud() {
    if (hudDashboardEl) hudDashboardEl.hidden = false;
    startHudTick();
  }

  function hideHud() {
    if (hudDashboardEl) hudDashboardEl.hidden = true;
    stopHudTick();
  }

  /* ---------- HUD generation ---------- */
  function generateHUD() {
    const f = form.elements;

    hudSubtitleEl.textContent = f.detector_name.value || 'Junction incident detector';
    hudDescEl.textContent = f.location.value
      ? `Location-specific alert system for ${f.location.value}. Threshold: ${f.threshold.value || 'speed drop + queue buildup'}.`
      : 'Complete the workflow to preview the incident detection HUD.';
    hudSummaryEl.textContent = f.diversion.value
      ? `Response: ${f.diversion.value}`
      : 'Monitor approaches, detect incidents, and coordinate response with supporting evidence.';
    hudStatusEl.textContent = 'All clear';
    hudStatusEl.style.color = 'var(--c-ok)';
    S.hudGenerated = true;

    /* Reset alert log */
    alertLog = [];
    addAlert('HUD initialized — monitoring north approach');

    /* Show the interactive HUD */
    showHud();
  }

  /* ---------- context JSON ---------- */
  function buildContextJSON() {
    const f = form.elements;
    return {
      detector_id: 'urban_mobility_v1',
      challenge: '02_vehicles_ai_5g',
      persona: {
        role: 'Site security & traffic teams',
        goal: 'Detect unsafe vehicle behaviour and deliver timely, location-specific alerts',
      },
      monitored_location: f.location.value || null,
      baseline: {
        approach_speed: f.baseline_speed.value || '31 km/h',
        approaches: (f.approaches.value || '').split(',').map((s) => s.trim()).filter(Boolean),
      },
      detection: {
        issue_types: [...S.issues],
        threshold: f.threshold.value || null,
        queue_trigger: f.queue_trigger.value || null,
        evidence_types: [...S.evidence],
        evidence_description: f.evidence_desc.value || null,
      },
      false_alarm_guards: {
        rules: [...S.guards],
        stale_timeout: f.stale_timeout.value || null,
        cycle_window: f.cycle_window.value || null,
        exclusions: (f.exclusions.value || '').split(',').map((s) => s.trim()).filter(Boolean),
      },
      response: {
        actions: [...S.response],
        urgency_levels: f.urgency.value || null,
        responder: f.responder.value || null,
        diversion_plan: f.diversion.value || null,
      },
      data_source: f.data_source.value || '5g_camera',
      alert_labels: (f.alert_labels.value || '').split(',').map((s) => s.trim()).filter(Boolean),
      hud_widgets: [
        'site_map_alerts', 'approach_speed_gauges', 'queue_indicators',
        'evidence_snapshot_panel', 'incident_timeline', 'urgency_selector',
        'diversion_recommender', 'human_confirmation_gate',
      ],
      simulation_stages: ['monitor', 'detect', 'coordinate'],
      status: 'planning_only',
    };
  }

  function colorJSON(s) {
    return esc(s)
      .replace(/&quot;([^&]+)&quot;:/g, '<span class="k">&quot;$1&quot;</span>:')
      .replace(/: &quot;([^&]*)&quot;/g, ': <span class="s">&quot;$1&quot;</span>');
  }

  /* ---------- preview render ---------- */
  function renderPreview() {
    renderChips();
    renderReview();
    updateScene();
    const rawJson = JSON.stringify(buildContextJSON(), null, 2);
    jsonEl.innerHTML = colorJSON(rawJson);
    jsonMetaEl.textContent = `${rawJson.length} bytes · synthetic`;
  }

  /* ---------- step management ---------- */
  const show = () => {
    panels.forEach((p, i) => { p.hidden = i !== step; });
    stepBtns.forEach((b, i) => {
      if (i === step) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
      const label = TITLES[i].split('· ')[1];
      const num = i < step ? '✓' : `0${i + 1}`;
      b.innerHTML = `<span class="cv-step-num">${esc(num)}</span> ${esc(label)}`;
    });
    document.querySelector('#cv-back').disabled = step === 0;
    document.querySelector('#cv-next').hidden = step === 4;
    /* HUD only visible on step 4 after generation */
    if (step === 4 && S.hudGenerated) {
      showHud();
    } else {
      hideHud();
    }
    renderPreview();
  };

  /* ---------- load example scenario ---------- */
  function loadExample() {
    const f = form.elements;
    f.location.value = 'Building A entrance junction';
    f.baseline_speed.value = '31 km/h';
    f.approaches.value = 'North approach, South approach, Pedestrian crossing';
    f.threshold.value = 'Speed drops below 9 km/h for 60s';
    f.queue_trigger.value = '6+ queued vehicles';
    f.evidence_desc.value = '5G edge snapshot, timestamped telemetry, camera clip before and during incident';
    f.stale_timeout.value = '30s without update';
    f.cycle_window.value = 'Compare 3 consecutive signal cycles';
    f.exclusions.value = 'Red light stops, drop-off pauses, signal-cycle queues';
    f.urgency.value = 'Advisory, Warning, Critical';
    f.responder.value = 'Ground marshal + security lead';
    f.diversion.value = 'Redirect north approach to east access; keep pedestrian crossing and emergency access clear';
    f.detector_name.value = 'Junction A incident detector';
    f.data_source.value = '5g_camera';
    f.alert_labels.value = 'normal, speeding, wrong_way, obstructed_access, queue_buildup, stalled';
    S.issues = new Set(['speeding', 'obstructed', 'queue_buildup', 'stalled']);
    S.evidence = new Set(['edge_snapshot', 'telemetry', 'camera_clip', 'speed_trace', 'queue_count']);
    S.guards = new Set(['cycle_compare', 'dwell_duration', 'stale_flag', 'human_confirm', 'crosswalk_check']);
    S.response = new Set(['location_alert', 'diversion', 'marshal_dispatch', 'pedestrian_hold', 'emergency_clear', 'timeline_update']);
    S.sim = 0;
    S.hudGenerated = false;
    step = 4;
    show();
    generateHUD();
    say('Loaded stalled-vehicle scenario. HUD is live — use Monitor -> Detect -> Coordinate to watch it respond.');
  }

  /* ---------- event wiring ---------- */
  document.querySelector('#cv-next').onclick = () => { if (step < 4) { step++; show(); } };
  document.querySelector('#cv-back').onclick = () => { if (step > 0) { step--; show(); } };
  stepBtns.forEach((b) => { b.onclick = () => { step = Number(b.dataset.step); show(); }; });
  document.querySelector('#cv-example').onclick = loadExample;
  document.querySelector('#cv-generate').onclick = () => {
    if (!form.reportValidity()) return;
    generateHUD();
    say('Incident detection HUD generated. Use Monitor -> Detect -> Coordinate to simulate alert states.');
  };

  /* Camera view switcher */
  document.querySelectorAll('.cv-cam-btn').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('.cv-cam-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      camView = Number(btn.dataset.cam);
      renderCamera();
    };
  });

  /* Widget toggle buttons (Live / Pause) */
  document.querySelectorAll('.cv-widget-btn').forEach((btn) => {
    btn.onclick = () => {
      const pressed = btn.getAttribute('aria-pressed') === 'true';
      btn.setAttribute('aria-pressed', String(!pressed));
      btn.textContent = !pressed ? 'Live' : 'Paused';
    };
  });

  /* HUD close button */
  const hudCloseBtn = document.getElementById('cv-hud-close');
  if (hudCloseBtn) {
    hudCloseBtn.onclick = () => {
      S.hudGenerated = false;
      hideHud();
      say('HUD closed. Click Generate to reopen.');
    };
  }

  document.addEventListener('click', (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.dataset.set) {
      const set = S[t.dataset.set];
      const k = t.dataset.key;
      if (set.has(k)) set.delete(k); else set.add(k);
      renderPreview();
      return;
    }
    if (t.dataset.sim !== undefined) {
      S.sim = Number(t.dataset.sim);
      updateScene();
      return;
    }
  });

  form.addEventListener('input', () => { renderPreview(); });

  /* ---------- live demo mode ----------
   * Authentic human-like walkthrough: types into fields character by character
   * with variable timing and natural pauses, clicks chips one at a time, and
   * navigates between steps with realistic delays.
   * Exposed on window.cvPlayDemo so the capture script can trigger it.
   */

  /* Human-like typing: each character arrives with variable delay.
   * Base delay varies per character; occasional longer pauses simulate thinking.
   * Returns a promise that resolves when the full string is typed. */
  function humanType(inputEl, text, opts = {}) {
    const speed = opts.speed || 1;  // multiplier: 1 = normal, 0.5 = fast
    const onInput = () => inputEl.dispatchEvent(new Event('input', { bubbles: true }));
    return text.split('').reduce((chain, char, i) => {
      return chain.then(() => {
        inputEl.value += char;
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
        onInput();
        // Variable delay: 30-90ms base, occasional 200-400ms thinking pause
        let delay = (35 + Math.random() * 55) / speed;
        if (Math.random() < 0.08) delay += 180 + Math.random() * 220; // thinking pause
        // Slightly longer after spaces and punctuation
        if (char === ' ' || char === ',' || char === ';') delay += 40 + Math.random() * 60;
        return new Promise((r) => setTimeout(r, delay));
      });
    }, Promise.resolve());
  }

  /* Click a chip with a natural pause before and after */
  function humanClickChip(setName, key, opts = {}) {
    const speed = opts.speed || 1;
    const preDelay = (200 + Math.random() * 300) / speed;
    return new Promise((r) => setTimeout(r, preDelay)).then(() => {
      const btn = document.querySelector(`[data-set="${setName}"][data-key="${key}"]`);
      if (btn) {
        btn.click();
        // Brief visual settle after click
        const postDelay = (120 + Math.random() * 180) / speed;
        return new Promise((r) => setTimeout(r, postDelay));
      }
    });
  }

  /* Click any element with a natural pre-delay */
  function humanClick(el, opts = {}) {
    const speed = opts.speed || 1;
    const preDelay = (150 + Math.random() * 250) / speed;
    return new Promise((r) => setTimeout(r, preDelay)).then(() => {
      if (typeof el === 'string') el = document.querySelector(el);
      if (el) el.click();
      const postDelay = (100 + Math.random() * 150) / speed;
      return new Promise((r) => setTimeout(r, postDelay));
    });
  }

  /* Wait with a natural pause (for reading/scanning) */
  function humanPause(ms, opts = {}) {
    const speed = opts.speed || 1;
    const jitter = ms * 0.2 * (Math.random() - 0.5);
    return new Promise((r) => setTimeout(r, (ms + jitter) / speed));
  }

  /* Clear a field by backspacing (simulates selecting-all + delete) */
  function clearField(inputEl) {
    inputEl.value = '';
    inputEl.dispatchEvent(new Event('input', { bubbles: true }));
    return new Promise((r) => setTimeout(r, 50 + Math.random() * 80));
  }

  /* Focus an input with a natural delay before typing starts */
  function focusField(inputEl, opts = {}) {
    const speed = opts.speed || 1;
    inputEl.focus();
    inputEl.value = '';
    const focusDelay = (100 + Math.random() * 200) / speed;
    return new Promise((r) => setTimeout(r, focusDelay));
  }

  /* The scenario data — same as loadExample but typed interactively */
  const SCENARIO = {
    step0: {
      chips: ['speeding', 'obstructed', 'queue_buildup', 'stalled'],
      fields: [
        ['location', 'Building A entrance junction'],
        ['baseline_speed', '31 km/h'],
        ['approaches', 'North approach, South approach, Pedestrian crossing'],
      ],
    },
    step1: {
      chips: ['edge_snapshot', 'telemetry', 'camera_clip', 'speed_trace', 'queue_count'],
      fields: [
        ['threshold', 'Speed drops below 9 km/h for 60s'],
        ['queue_trigger', '6+ queued vehicles'],
        ['evidence_desc', '5G edge snapshot, timestamped telemetry, camera clip before and during incident'],
      ],
    },
    step2: {
      chips: ['cycle_compare', 'dwell_duration', 'stale_flag', 'human_confirm', 'crosswalk_check'],
      fields: [
        ['stale_timeout', '30s without update'],
        ['cycle_window', 'Compare 3 consecutive signal cycles'],
        ['exclusions', 'Red light stops, drop-off pauses, signal-cycle queues'],
      ],
    },
    step3: {
      chips: ['location_alert', 'diversion', 'marshal_dispatch', 'pedestrian_hold', 'emergency_clear', 'timeline_update'],
      fields: [
        ['urgency', 'Advisory, Warning, Critical'],
        ['responder', 'Ground marshal + security lead'],
        ['diversion', 'Redirect north approach to east access; keep pedestrian crossing and emergency access clear'],
      ],
    },
    step4: {
      chips: [],
      fields: [
        ['detector_name', 'Junction A incident detector'],
        ['alert_labels', 'normal, speeding, wrong_way, obstructed_access, queue_buildup, stalled'],
      ],
      select: ['data_source', '5g_camera'],
    },
  };

  let demoRunning = false;
  let demoAbort = false;

  async function runDemoStep(stepNum, opts) {
    const data = SCENARIO['step' + stepNum];
    if (!data) return;

    // Navigate to the step
    step = stepNum;
    show();
    say(data.msg || '');
    await humanPause(600, opts);

    // Click chips one by one with natural pauses
    for (const chipKey of data.chips) {
      if (demoAbort) return;
      await humanClickChip(data.chipSet || chipSetForStep(stepNum), chipKey, opts);
    }

    // Type into each field
    for (const [name, value] of data.fields) {
      if (demoAbort) return;
      const input = form.elements[name];
      if (!input) continue;
      await focusField(input, opts);
      await humanType(input, value, opts);
      await humanPause(200, opts);
    }

    // Handle selects
    if (data.select) {
      for (const [name, value] of data.select) {
        if (demoAbort) return;
        const sel = form.elements[name];
        if (sel) {
          await humanClick(sel, opts);
          await humanPause(150, opts);
          sel.value = value;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
          sel.dispatchEvent(new Event('input', { bubbles: true }));
          await humanPause(200, opts);
        }
      }
    }
  }

  // Map step number to chip set name
  function chipSetForStep(stepNum) {
    return ['issues', 'evidence', 'guards', 'response'][stepNum] || '';
  }

  // Fix SCENARIO to include chipSet per step
  SCENARIO.step0.chipSet = 'issues';
  SCENARIO.step1.chipSet = 'evidence';
  SCENARIO.step2.chipSet = 'guards';
  SCENARIO.step3.chipSet = 'response';

  async function runLiveDemo(opts = {}) {
    const speed = opts.speed || 1;
    demoRunning = true;
    demoAbort = false;

    // Reset the form to a clean state
    S.issues = new Set();
    S.evidence = new Set();
    S.guards = new Set();
    S.response = new Set();
    S.sim = 0;
    S.hudGenerated = false;
    form.reset();
    step = 0;
    show();

    say('Starting the Safer Urban Mobility challenge walkthrough…');
    await humanPause(800, opts);

    // Step 0: Detect issue — type fields and select chips
    await runDemoStep(0, opts);
    if (demoAbort) return;

    // Switch scene to detect
    S.sim = 1; updateScene();
    say('The isometric scene lights up — the stalled vehicle pulses amber, queue builds on the north approach.');
    await humanPause(2500, opts);

    // Step 1: Verify evidence
    await runDemoStep(1, opts);
    if (demoAbort) return;
    await humanPause(400, opts);

    // Step 2: Guard false alarms
    await runDemoStep(2, opts);
    if (demoAbort) return;
    await humanPause(400, opts);

    // Step 3: Coordinate response
    await runDemoStep(3, opts);
    if (demoAbort) return;

    // Switch scene to coordinate
    S.sim = 2; updateScene();
    say('Step 4 — Coordinate: location-specific alert raised, diversion routed, pedestrian crossings kept clear.');
    await humanPause(2000, opts);

    // Step 4: Generate HUD
    await runDemoStep(4, opts);
    if (demoAbort) return;

    // Check the confirmation checkbox
    const confirm = form.elements.confirmed;
    if (confirm) {
      await humanClick(confirm, opts);
    }
    await humanPause(300, opts);

    // Click Generate HUD
    const genBtn = document.getElementById('cv-generate');
    if (genBtn) {
      say('Generating the incident detection HUD…');
      await humanClick(genBtn, opts);
    }
    await humanPause(1500, opts);

    // Cycle through the simulation stages for the final showcase
    S.sim = 0; updateScene();
    await humanPause(1200, opts);
    S.sim = 1; updateScene();
    await humanPause(1200, opts);
    S.sim = 2; updateScene();
    await humanPause(1500, opts);

    say('Demo complete. The incident detection HUD shows site map, speed gauges, queue indicators, evidence panel, and incident timeline.');
    demoRunning = false;
    demoBtn.textContent = 'Play live demo';
    demoBtn.dataset.playing = 'false';
  }

  function startDemo() {
    if (demoRunning) {
      demoAbort = true;
      demoRunning = false;
      demoBtn.textContent = 'Play live demo';
      demoBtn.dataset.playing = 'false';
      say('Demo stopped.');
      return;
    }
    demoBtn.textContent = 'Stop demo';
    demoBtn.dataset.playing = 'true';
    runLiveDemo({ speed: 1 });
  }

  /* Expose for the capture script and the play button */
  window.cvPlayDemo = startDemo;
  window.cvDemoState = () => ({ running: demoRunning });

  /* Auto-resize textareas so typed text is always visible */
  function autoResizeTextarea(ta) {
    ta.style.height = 'auto';
    ta.style.height = `${ta.scrollHeight}px`;
  }
  form.querySelectorAll('textarea').forEach((ta) => {
    ta.addEventListener('input', () => autoResizeTextarea(ta));
    autoResizeTextarea(ta);
  });

  let demoBtn = null;
  demoBtn = document.getElementById('cv-demo');
  if (demoBtn) demoBtn.addEventListener('click', startDemo);
  buildScene();
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    setInterval(() => {
      /* Subtle vehicle jitter for liveliness */
      if (S.sim === 0) {
        const vehicles = sceneEl.querySelectorAll('.vehicle');
        vehicles.forEach((v) => {
          v.style.transform = `translateY(${(Math.random() - 0.5) * 2}px)`;
        });
      }
    }, 1500);
  }
  show();
})();
