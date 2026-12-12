(() => {
  const api = '/api/detector-discovery/drafts';
  const simApi = '/api/detector-discovery/simulation';

  function ensureSceneSvg() {
    let scene = document.getElementById('scene');
    if (scene) return scene;
    const host = document.getElementById('scene-host');
    if (!host) return null;
    scene = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    scene.setAttribute('id', 'scene');
    scene.setAttribute('viewBox', '0 0 800 560');
    scene.setAttribute('class', 'mt-2 w-full');
    scene.setAttribute('role', 'img');
    scene.setAttribute('aria-label', 'Isometric plant room that lights up as you describe your detector');
    host.appendChild(scene);
    return scene;
  }
  ensureSceneSvg();

  const SIM_STATES = ['normal', 'unusual', 'missing'];
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const form = document.querySelector('#wizard');
  const msg = document.querySelector('#message');
  const panels = [...document.querySelectorAll('[data-panel]')];
  const stepBtns = [...document.querySelectorAll('[data-step]')];
  const sceneEl = ensureSceneSvg();
  const sceneTagEl = document.getElementById('scenetag');
  const simEl = document.getElementById('sim');
  const readingsEl = document.getElementById('readings');
  const wiringEl = document.getElementById('wiring');
  const detailEl = document.getElementById('detail');
  const jsonEl = document.getElementById('json');
  const jsonMetaEl = document.getElementById('jsonmeta');
  const reviewSummaryEl = document.getElementById('review-summary');
  const openProjectLink = document.getElementById('open-project-link');
  const reviseBtn = document.getElementById('revise-draft');
  const reviseHelp = document.getElementById('revise-help');
  const finalizedBar = document.getElementById('finalized-resume-bar');
  const finalizedText = document.getElementById('finalized-resume-text');
  const finalizedProjectLink = document.getElementById('finalized-project-link');
  const reviseLatestBtn = document.getElementById('revise-latest-draft');
  const templateNoteEl = document.getElementById('template-capability-note');
  const projectRecipeEl = document.getElementById('project-recipe');
  const previewModel = document.querySelector('[name="preview_model"]');

  const RECIPE_MODALITIES = {
    'vision-detection': 'image',
    'handwriting-ocr': 'image',
    'audio-classification': 'audio',
    'tabular-prediction': 'table',
    'text-classification': 'text',
    'document-fields': 'text',
    'signal-classification': 'time_series',
  };
  let recipesByKey = new Map();

  const ASSETS = [
    ['lift', 'Lifts & escalators', 1],
    ['switch', 'Electrical switchgear', 1],
    ['chiller', 'Chillers & cooling towers', 2],
    ['pump', 'Chilled-water pumps', 3],
  ];
  const ASSET_NAME = Object.fromEntries(ASSETS.map((a) => [a[0], a[1]]));
  const MODES = {
    lift: ['door_cycle_drift', 'motor_overcurrent', 'belt_slip'],
    switch: ['thermal_hotspot', 'phase_imbalance'],
    chiller: ['bearing_wear', 'motor_overheating', 'refrigerant_pressure_drift'],
    pump: ['bearing_wear', 'cavitation', 'flow_loss'],
  };
  const SENSORS = [
    ['thermal', 'Radiometric thermal camera'],
    ['rgb', 'RGB camera'],
    ['ct', '3-phase CT power meter'],
    ['vib', 'Tri-axial MEMS vibration'],
    ['vfd', 'VFD telemetry'],
    ['bms', 'BMS points (temp / status)'],
    ['fp', 'Flow & pressure transmitters'],
  ];
  const SNAME = Object.fromEntries(SENSORS);
  const CAPTURE = [
    ['bms', 'Existing BMS / PLC sensors'],
    ['iot', 'Retrofit IoT nodes'],
    ['fixed', 'Fixed cameras'],
    ['hand', 'Handheld cameras'],
  ];
  const ENV = [
    ['plant', 'Plant room'],
    ['riser', 'Electrical riser'],
    ['base', 'Basement pump room'],
    ['roof', 'Rooftop towers'],
  ];
  const PROTO = {
    'BACnet/IP': { d: 'in', port: '47808/udp', src: 'Building Management System (example)', rate: '0.2 Hz (example)', desc: 'Planning example: BMS tags for chiller, pump and lift status. Not attached to a building network here.', cfg: '# example only — not applied\nadapter: bacnet_ip\ndevice_range: 1000-1999\nobjects: [AI, BI, MSV]\npoll_s: 5' },
    'Modbus TCP': { d: 'in', port: '502/tcp', src: 'Power meters / VFDs (example)', rate: '1 Hz (example)', desc: 'Planning example: register poll on an OT network. Not polled from this screen.', cfg: '# example only — not applied\nadapter: modbus_tcp\nunit_id: 1..8\nregisters: [40001..40040]\npoll_ms: 1000' },
    'OPC UA': { d: 'in', port: '4840/tcp', src: 'PLCs and vibration gateways (example)', rate: '1 Hz (example)', desc: 'Planning example: structured subscribe transport. Selecting it does not open a session.', cfg: '# example only — not applied\nadapter: opcua\nsecurity: SignAndEncrypt\nsubscribe: ns=2;s=Plant.*' },
    'MQTT': { d: 'in', port: '1883/tcp (8883 TLS)', src: 'Retrofit sensors (example)', rate: '1–10 Hz (example)', desc: 'Planning example: MQTT over TLS. No broker session starts from this choice.', cfg: '# example only — not applied\nadapter: mqtt\ntopic: plant/+/vibration\ntls: true\nqos: 1' },
    'LoRaWAN': { d: 'in', port: '1700/udp -> MQTT', src: 'Remote plant rooms (example)', rate: '0.02 Hz (example)', desc: 'Planning example: low-power long-range nodes. Not provisioned from this screen.', cfg: '# example only — not applied\nadapter: lorawan\nnetwork_server: chirpstack\nuplink_topic: application/+/device/+/event/up' },
    'RTSP / ONVIF': { d: 'in', port: '554/tcp · 3702/udp', src: 'Thermal / RGB cameras (example)', rate: '15 fps (example)', desc: 'Planning example: camera stream candidate. No live preview starts here.', cfg: '# example only — not applied\nadapter: rtsp\nurl: rtsp://cam-example/stream1\ndecode_fps: 15\nthermal_radiometric: false' },
    'BLE': { d: 'in', port: '—', src: 'Handheld inspection beacons (example)', rate: 'on demand (example)', desc: 'Planning example: short-range pairing. Not scanning from this screen.', cfg: '# example only — not applied\nadapter: ble\nscan_s: 10' },
    'WebSockets (WSS)': { d: 'out', port: '443/tcp', tgt: 'Operator HUD (planned)', desc: 'Planned example sink for HUD updates. Nothing is pushed while you plan.', cfg: '# example only — not applied\nsink: websocket\nchannel: hud/{detector_id}\nmax_hz: 10' },
    'SSE': { d: 'out', port: '443/tcp', tgt: 'Operator HUD fallback (planned)', desc: 'Planned one-way push example. Not streaming from this screen.', cfg: '# example only — not applied\nsink: sse\npath: /api/hud/stream' },
    'REST webhook': { d: 'out', port: '443/tcp', tgt: 'CMMS work-order (planned)', desc: 'Planned hand-off example. Does not create work orders or control equipment.', cfg: '# example only — not applied\nsink: webhook\nurl: https://cmms.example/api/work-orders\nauth: bearer\npayload: work_order_v1' },
    'Telegram / Slack / SMTP': { d: 'out', port: '443 · 587/tcp', tgt: 'Technician notice (planned)', desc: 'Planned human notice example. No message is sent from this screen.', cfg: '# example only — not applied\nsink: chat\nchannel: oncall-om\nattach: annotated_frame' },
    'InfluxDB / Timescale': { d: 'out', port: '8086 · 5432/tcp', tgt: 'Trend store (planned)', desc: 'Planned time-series logging example. No points are written here.', cfg: '# example only — not applied\nsink: tsdb\nretention: 90d\nmeasurement: asset_health' },
    'S3 / MinIO': { d: 'out', port: '9000/tcp', tgt: 'Evidence archive (planned)', desc: 'Planned object store example. No frames or reports are archived here.', cfg: '# example only — not applied\nsink: object_store\nbucket: athena-evidence' },
  };
  const INS = Object.keys(PROTO).filter((k) => PROTO[k].d === 'in');
  const OUTS = Object.keys(PROTO).filter((k) => PROTO[k].d === 'out');
  const SUGGEST = { bms: 'BACnet/IP', ct: 'Modbus TCP', vfd: 'Modbus TCP', fp: 'Modbus TCP', vib: 'MQTT', thermal: 'RTSP / ONVIF', rgb: 'RTSP / ONVIF' };
  /* D02: plain-language source choices (Aina). Selection plans a draft only — does not connect equipment. */
  const SOURCE_PLAIN = [
    {
      id: 'unknown',
      label: 'Not sure yet — I will ask my technician',
      help: 'You can keep going without technical names. We store “unknown” and leave equipment disconnected.',
      protocol: 'unknown',
      protocol_custom: '',
      inp: null,
    },
    {
      id: 'mqtt_tls',
      label: 'Sensors send readings over the internet',
      help: 'Typical for retrofit vibration or power nodes (MQTT over TLS). Planning only — no broker session starts here.',
      protocol: 'MQTT/MQTTS',
      protocol_custom: '',
      inp: 'MQTT',
    },
    {
      id: 'https_json',
      label: 'Another system posts numbers as JSON',
      help: 'HTTPS JSON from a gateway or app. Planning only — Athena does not open a live endpoint from this choice.',
      protocol: 'custom',
      protocol_custom: 'HTTPS JSON',
      inp: null,
    },
    {
      id: 'camera',
      label: 'Camera video or still images',
      help: 'Thermal or RGB cameras (RTSP / files). Planning only — no live preview starts here.',
      protocol: 'RTSP',
      protocol_custom: '',
      inp: 'RTSP / ONVIF',
    },
    {
      id: 'building_meters',
      label: 'Building or factory meters already installed',
      help: 'Existing BMS, power meters, or drives (often BACnet or Modbus). Planning only — nothing is polled from this screen.',
      protocol: 'Modbus TCP',
      protocol_custom: '',
      inp: 'Modbus TCP',
    },
    {
      id: 'other',
      label: 'Something else',
      help: 'Describe it in your own words below. We keep it as a custom plan note — still not connected.',
      protocol: 'custom',
      protocol_custom: '',
      inp: null,
    },
  ];
  const SOURCE_PLAIN_BY_ID = Object.fromEntries(SOURCE_PLAIN.map((s) => [s.id, s]));
  const TITLES = ['1 · Role & goal', '2 · Asset & failure', '3 · Environment & sensors', '4 · Data in / out', '5 · Generate HUD'];
  /* Keyword detection rules grouped by target set.
     Each entry maps a regex source string to the key added into S[set] when matched. */
  const DETECT_RULES = {
    assets: [
      ['lift|elevator|escalator', 'lift'],
      ['switchgear|panel|electrical|breaker|egress|corridor', 'switch'],
      ['chiller|cooling tower|hvac', 'chiller'],
      ['pump|leak|water|seal|moisture', 'pump'],
    ],
    sensors: [
      ['thermal|hotspot|overheat', 'thermal'],
      ['camera|video|cctv|image|photo|visual|egress', 'rgb'],
      ['current|power|ct|imbalance', 'ct'],
      ['vibrat|bearing', 'vib'],
      ['vfd|drive', 'vfd'],
      ['bms|bacnet', 'bms'],
      ['flow|pressure|leak', 'fp'],
    ],
    inp: [
      ['bacnet', 'BACnet/IP'],
      ['modbus', 'Modbus TCP'],
      ['opc', 'OPC UA'],
      ['mqtt', 'MQTT'],
      ['lora', 'LoRaWAN'],
      ['rtsp|onvif|camera|video', 'RTSP / ONVIF'],
    ],
    out: [
      ['cmms|work order|maximo|sap|upkeep|odoo|webhook|maintenance queue', 'REST webhook'],
      ['telegram|whatsapp|slack|email|smtp', 'Telegram / Slack / SMTP'],
      ['influx|timescale|trend', 'InfluxDB / Timescale'],
      ['websocket|live hud|hud', 'WebSockets (WSS)'],
    ],
  };
  /* Pre-compile once for reuse. */
  const RULES = Object.fromEntries(
    Object.entries(DETECT_RULES).map(([set, rules]) => [set, rules.map(([p, key]) => [new RegExp(p, 'i'), key])])
  );

  /* Modality-driven config: widget labels, widget keys, layout mode, protocol hint and
     summary phrase — all keyed by data_modality so renderPreview() and collect() share one source. */
  const TELEMETRY = ['numeric', 'time_series'];
  const MODALITY_CONFIG = {
    numeric: {
      widgets: ['Asset status and severity', 'Latest readings with units and timestamp', 'Trend chart with selected time window', 'Stale or missing-data indicator', 'Human review / action queue'],
      widgetKeys: ['asset_status', 'latest_readings', 'trend', 'data_freshness', 'human_review'],
      layoutMode: 'condition-triage',
      hint: 'For numerical data, identify the source interface or transport and the readings, units, and sample rate; listed protocols are candidates only.',
      summaryPhrase: 'numerical / time-series data',
    },
    time_series: {
      widgets: ['Asset status and severity', 'Latest readings with units and timestamp', 'Trend chart with selected time window', 'Stale or missing-data indicator', 'Human review / action queue'],
      widgetKeys: ['asset_status', 'latest_readings', 'trend', 'data_freshness', 'human_review'],
      layoutMode: 'condition-triage',
      hint: 'For numerical data, identify the source interface or transport and the readings, units, and sample rate; listed protocols are candidates only.',
      summaryPhrase: 'numerical / time-series data',
    },
    mixed: {
      widgets: ['Asset health and severity', 'Sensor trend with units and timestamps', 'Evidence panel for camera/image input', 'Stale or missing-data indicator', 'Human review / action queue'],
      widgetKeys: ['asset_status', 'sensor_trend', 'visual_evidence', 'data_freshness', 'human_review'],
      layoutMode: 'evidence-review',
      hint: 'For mixed input, describe the camera and numerical sources and their interfaces separately; a single protocol may not cover both.',
      summaryPhrase: 'mixed data',
    },
    visual: {
      widgets: ['Visual evidence panel', 'Detection results and confidence', 'Capture timestamp and source status', 'Human review / action queue'],
      widgetKeys: ['visual_evidence', 'detection_results', 'capture_status', 'human_review'],
      layoutMode: 'evidence-review',
      hint: 'For camera or image input, identify how images or video are provided (for example RTSP or file upload); listed protocols are candidates only.',
      summaryPhrase: 'visual evidence',
    },
    other: {
      widgets: ['Asset status and severity', 'Source freshness and data-quality status', 'Evidence and trend panel (as applicable)', 'Human review / action queue'],
      widgetKeys: ['asset_status', 'data_freshness', 'evidence', 'human_review'],
      layoutMode: 'evidence-review',
      hint: 'Describe the source-specific interface or format; no connector is implied.',
      summaryPhrase: 'the selected source',
    },
    unknown: {
      widgets: ['Asset status and severity', 'Source freshness and data-quality status', 'Evidence and trend panel (as applicable)', 'Human review / action queue'],
      widgetKeys: ['asset_status', 'data_freshness', 'evidence', 'human_review'],
      layoutMode: 'evidence-review',
      hint: 'Select a data type to see which source and protocol details to capture. Unknown is acceptable.',
      summaryPhrase: 'the selected source',
    },
  };
  const modalityConfig = (m) => MODALITY_CONFIG[m] || MODALITY_CONFIG.unknown;
  const isTelemetry = (m) => TELEMETRY.includes(m);

  const S = {
    assets: new Set(),
    modes: new Set(),
    sensors: new Set(),
    capture: new Set(),
    env: new Set(),
    inp: new Set(),
    out: new Set(),
    sim: 0,
    focusZone: null,
    sel: null,
    sourceChoice: 'unknown',
    simPayload: null,
    simFetchError: null,
    simSeed: 'demo',
    recipe: '',
    preset: '',
    finalizedDraft: null,
  };

  let step = 0;
  let draftId = null;
  let revision = 1;
  let payload = { schema_version: '1.0', pack: { id: 'custom', version: '1' }, persona: {}, assets: [], sources: [], processing: [], outputs: [] };

  // All dynamic HTML fragments below sanitize interpolated values with esc().
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const say = (t) => { msg.textContent = t; };
  const chipHTML = (set, key, label) => `<button type="button" class="dd-chip" aria-pressed="${S[set].has(key)}" data-set="${set}" data-key="${esc(key)}">${esc(label)}</button>`;

  function extract(text) {
    let n = 0;
    for (const [set, rules] of Object.entries(RULES)) {
      const target = S[set];
      for (const [re, key] of rules) {
        if (re.test(text) && !target.has(key)) {
          target.add(key);
          n++;
        }
      }
    }
    /* Auto-assign a default failure mode to each asset that lacks one. */
    S.assets.forEach((a) => {
      if (![...S.modes].some((m) => m.startsWith(`${a}:`))) {
        S.modes.add(`${a}:${MODES[a][0]}`);
      }
    });
    return n;
  }

  /* ---------- isometric plant-room scene ---------- */
  const O = { x: 400, y: 90 };
  const U = 34;
  const V = 17;
  const Z = 26;
  const P = (x, y, z = 0) => [O.x + (x - y) * U, O.y + (x + y) * V - z * Z];
  const pts = (a) => a.map((p) => p.join(',')).join(' ');
  const poly = (a, c) => `<polygon points="${pts(a)}" class="${c}"/>`;
  function box(x, y, z, dx, dy, dz, extra = '', cls = '') {
    const t = [P(x, y, z + dz), P(x + dx, y, z + dz), P(x + dx, y + dy, z + dz), P(x, y + dy, z + dz)];
    const l = [P(x, y + dy, z), P(x + dx, y + dy, z), P(x + dx, y + dy, z + dz), P(x, y + dy, z + dz)];
    const r = [P(x + dx, y, z), P(x + dx, y + dy, z), P(x + dx, y + dy, z + dz), P(x + dx, y, z + dz)];
    return `<g class="${cls}">${poly(l, 'l')}${poly(r, 'r')}${poly(t, 't')}${extra}</g>`;
  }
  function pipe(a, w, col) {
    const d = a.map((p, i) => (i ? 'L' : 'M') + P(...p).join(' ')).join(' ');
    return `<path d="${d}" fill="none" stroke="var(--dark)" stroke-width="${w + 4}" stroke-linejoin="round" stroke-linecap="round"/><path d="${d}" fill="none" stroke="var(--top)" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/><path d="${d}" fill="none" stroke="${col}" stroke-width="2" class="flow" opacity=".85"/>`;
  }
  function sensorPin(x, y, z, id, shape) {
    const [sx, sy] = P(x, y, z);
    const sh = shape === 'cam'
      ? `<rect x="${sx - 7}" y="${sy - 5}" width="14" height="10" rx="2" fill="var(--c-accent)" stroke="var(--c-surface)" stroke-width="2"/>`
      : `<circle cx="${sx}" cy="${sy}" r="5" fill="var(--c-accent)" stroke="var(--c-surface)" stroke-width="2"/>`;
    return `<g class="sens" data-s="${id}"><circle cx="${sx}" cy="${sy}" r="5" fill="var(--c-accent)" class="ping"/>${sh}</g>`;
  }

  function buildScene() {
    let o = '';
    const F = [P(0, 0), P(10, 0), P(10, 10), P(0, 10)];
    o += `<polygon points="${pts([P(-0.4, -0.4, -0.3), P(10.4, -0.4, -0.3), P(10.4, 10.4, -0.3), P(-0.4, 10.4, -0.3)])}" fill="var(--dark)" opacity=".5"/><polygon points="${pts(F)}" fill="var(--floor)" stroke="var(--grid)"/>`;
    for (let i = 1; i < 10; i++) {
      o += `<line x1="${P(i, 0)[0]}" y1="${P(i, 0)[1]}" x2="${P(i, 10)[0]}" y2="${P(i, 10)[1]}" stroke="var(--grid)" opacity=".5"/><line x1="${P(0, i)[0]}" y1="${P(0, i)[1]}" x2="${P(10, i)[0]}" y2="${P(10, i)[1]}" stroke="var(--grid)" opacity=".5"/>`;
    }
    o += `<polygon points="${pts([P(0, 0, 0), P(10, 0, 0), P(10, 0, 5), P(0, 0, 5)])}" fill="var(--wallR)"/><polygon points="${pts([P(0, 0, 0), P(0, 10, 0), P(0, 10, 5), P(0, 0, 5)])}" fill="var(--wallL)"/>`;
    for (let i = 0; i < 4; i++) {
      const x = 6 + i * 0.9;
      o += `<polygon points="${pts([P(x, 0, 1.6), P(x + 0.6, 0, 1.6), P(x + 0.6, 0, 4), P(x, 0, 4)])}" fill="var(--dark)"/>`;
    }
    const lift = box(0.2, 6.2, 0, 2.6, 2.6, 4.6) + `<polygon points="${pts([P(0.9, 8.8, 0), P(2.1, 8.8, 0), P(2.1, 8.8, 3), P(0.9, 8.8, 3)])}" fill="var(--dark)"/>` + sensorPin(1.5, 7.5, 4.8, 'lift');
    let sw = '';
    for (let i = 0; i < 5; i++) {
      sw += box(0.2, 0.8 + i * 1.0, 0, 0.9, 0.85, 3.1, `<circle cx="${P(1.1, 1.4 + i, 2.4)[0]}" cy="${P(1.1, 1.4 + i, 2.4)[1]}" r="4" fill="var(--c-surface)"/>`);
    }
    sw += `<g id="hot" opacity="0"><polygon points="${pts([P(1.1, 2.8, 2.9), P(1.1, 3.7, 2.9), P(1.1, 3.7, 1.8), P(1.1, 2.8, 1.8)])}" fill="var(--c-warn)" opacity=".7"/><polygon points="${pts([P(1.1, 2.8, 2.9), P(1.1, 3.7, 2.9), P(1.1, 3.7, 1.8), P(1.1, 2.8, 1.8)])}" fill="none" stroke="var(--c-warn)" stroke-width="2" stroke-dasharray="4 3"/></g>` + sensorPin(0.65, 3, 3.4, 'panel') + sensorPin(1.1, 1.8, 3.4, 'cam', 'cam');
    let ch = box(6, 0.6, 0, 3.6, 2.4, 2.4);
    for (let k = 0; k < 2; k++) {
      const c = P(7.1 + k * 1.6, 1.8, 2.4);
      ch += `<ellipse cx="${c[0]}" cy="${c[1]}" rx="30" ry="15" fill="var(--dark)"/><ellipse class="spin" cx="${c[0]}" cy="${c[1]}" rx="22" ry="10" fill="none" stroke="var(--top)" stroke-width="3" stroke-dasharray="14 8"/>`;
    }
    ch += `<g id="chpump">${box(6.4, 3.3, 0, 1.6, 1, 0.9)}${box(8, 3.4, 0, 0.8, 0.8, 0.7)}</g>` + sensorPin(7.8, 1.8, 2.9, 'chiller') + sensorPin(7.2, 3.8, 1.3, 'chpump') + sensorPin(9.3, 3.5, 2.6, 'chcam', 'cam');
    const pu = pipe([[3, 5.5, 0.4], [3, 7.5, 0.4], [6, 7.5, 0.4], [6, 6, 0.4], [8, 6, 0.4]], 8, 'var(--c-purple)')
      + pipe([[6, 3.5, 0.4], [6, 6, 0.4]], 8, 'var(--c-purple)')
      + pipe([[3, 5.5, 0.4], [3, 1.5, 1.2], [6, 1.5, 1.2]], 7, 'var(--c-accent)')
      + box(3.6, 6.6, 0, 2, 1.2, 1) + box(5.6, 6.8, 0, 0.8, 0.8, 0.8) + box(3.2, 6.8, 0, 0.4, 0.8, 0.5)
      + sensorPin(4.6, 7.2, 1.4, 'flow') + sensorPin(7.2, 6, 1.1, 'pressure');
    o += `<g class="zone" id="g1">${lift}${sw}</g><g class="zone" id="g2">${ch}</g><g class="zone" id="g3">${pu}</g>`;
    const co = (id, n, l, f, to, end, c) => {
      const [a, b] = P(...f);
      return `<g class="zone" id="c${id}"><polyline points="${a},${b} ${to[0]},${to[1]} ${end ? to[0] + 14 : to[0] - 14},${to[1]}" fill="none" stroke="${c}" stroke-width="1.5"/><circle cx="${a}" cy="${b}" r="3" fill="${c}"/><text x="${end ? to[0] + 18 : to[0] - 18}" y="${to[1] + 5}" text-anchor="${end ? 'start' : 'end'}" font-size="14" font-weight="700" fill="${c}">${n} ${l}</text></g>`;
    };
    o += co(1, '01', 'LIFT & PANEL', [0.7, 2.5, 3.4], [150, 100], true, 'var(--c-accent)')
      + co(2, '02', 'CHILLER UNIT', [8.2, 3.8, 0.8], [690, 300], false, 'var(--c-accent)')
      + co(3, '03', 'COOLING LOOP', [3.4, 7.4, 0.6], [140, 470], true, 'var(--c-purple)');
    o += ['M14 44V14H44', 'M756 14H786V44', 'M14 516V546H44', 'M786 516V546H756'].map((d) => `<path d="${d}" fill="none" stroke="var(--c-text-2)" stroke-width="2"/>`).join('')
      + `<text id="hudtag" x="400" y="548" text-anchor="middle" font-size="12" fill="var(--c-text-2)"></text>`;
    sceneEl.innerHTML = o;
  }

  function zonesActive() {
    const z = new Set();
    S.assets.forEach((a) => {
      const entry = ASSETS.find((x) => x[0] === a);
      if (entry) z.add(entry[2]);
    });
    if (S.assets.has('chiller')) z.add(2);
    return z;
  }

  function simStateName() {
    return SIM_STATES[S.sim] || 'normal';
  }

  function applySourceChoice(id, { render = true } = {}) {
    const choice = SOURCE_PLAIN_BY_ID[id] || SOURCE_PLAIN_BY_ID.unknown;
    S.sourceChoice = choice.id;
    const protocolEl = form.elements.protocol;
    const customEl = form.elements.protocol_custom;
    if (protocolEl) protocolEl.value = choice.protocol;
    if (customEl) {
      if (choice.id === 'other' && customEl.value.trim()) {
        /* keep free-text custom name the user already typed */
      } else {
        customEl.value = choice.protocol_custom || '';
      }
    }
    if (choice.id === 'unknown') {
      S.inp = new Set();
    } else if (choice.inp) {
      S.inp = new Set([choice.inp]);
    } else if (choice.id === 'https_json') {
      S.inp = new Set();
    }
    document.querySelectorAll('[data-source-choice]').forEach((btn) => {
      const on = btn.getAttribute('data-source-choice') === choice.id;
      btn.setAttribute('aria-checked', on ? 'true' : 'false');
      btn.classList.toggle('ring-2', on);
      btn.classList.toggle('ring-a-accent', on);
      btn.classList.toggle('border-a-accent', on);
      btn.classList.toggle('bg-a-accent-soft', on);
    });
    const help = document.getElementById('source-choice-help');
    if (help) help.textContent = choice.help;
    const tech = document.getElementById('tech-protocol-panel');
    if (tech) tech.open = choice.id === 'other' || choice.id === 'building_meters';
    const banner = document.getElementById('source-choice-banner');
    if (banner) {
      banner.textContent = 'Planning only — choosing a source does not connect equipment or start a live feed.';
    }
    if (render) renderPreview();
  }

  async function refreshSimulation() {
    const state = simStateName();
    const url = `${simApi}?scenario=plant_room_pump&state=${encodeURIComponent(state)}&seed=${encodeURIComponent(S.simSeed || 'demo')}`;
    try {
      const res = await fetch(url, {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!res.ok) {
        S.simFetchError = `simulation ${res.status}`;
        S.simPayload = null;
        updateScene();
        return;
      }
      const data = await res.json();
      if (!data || data.provenance !== 'simulated') {
        S.simFetchError = 'unexpected simulation payload';
        S.simPayload = null;
        updateScene();
        return;
      }
      S.simPayload = data;
      S.simFetchError = null;
      updateScene();
    } catch (err) {
      S.simFetchError = 'simulation unavailable';
      S.simPayload = null;
      updateScene();
    }
  }

  function updateScene() {
    const z = zonesActive();
    const any = z.size > 0;
    [1, 2, 3].forEach((i) => {
      let op;
      if (S.focusZone !== null) {
        op = i === S.focusZone ? 1 : 0.22;
      } else {
        const on = z.has(i) || (!any && step < 1);
        op = on ? 1 : (any ? 0.18 : 0.55);
      }
      ['g', 'c'].forEach((p) => {
        const node = document.getElementById(p + i);
        if (node) node.style.opacity = op;
      });
    });
    const has = (k) => S.sensors.has(k);
    const show = {
      lift: has('vib') && S.assets.has('lift'),
      panel: has('ct') || has('thermal') || has('bms'),
      cam: has('thermal') || has('rgb'),
      chiller: has('vib') || has('thermal') || has('bms'),
      chpump: has('vib') || has('vfd'),
      chcam: has('thermal') || has('rgb'),
      flow: has('fp'),
      pressure: has('fp'),
    };
    document.querySelectorAll('.sens').forEach((e) => {
      e.style.display = show[e.dataset.s] ? '' : 'none';
    });
    const drift = S.sim === 1;
    document.getElementById('chpump').classList.toggle('fault', drift && S.assets.has('chiller'));
    document.getElementById('hot').setAttribute('opacity', drift && has('thermal') && S.assets.has('switch') ? '1' : '0');
    document.querySelectorAll('[data-s="chiller"] circle,[data-s="chpump"] circle').forEach((e) => {
      e.setAttribute('fill', drift && S.assets.has('chiller') ? 'var(--c-warn)' : 'var(--c-accent)');
    });
    const c2Text = document.getElementById('c2').querySelector('text');
    c2Text.textContent = drift ? '02 EXAMPLE · UNUSUAL' : '02 CHILLER UNIT';
    c2Text.setAttribute('fill', drift ? 'var(--c-warn)' : 'var(--c-accent)');
    document.getElementById('hudtag').textContent = !any
      ? '· EXAMPLE SCENE · PICK ASSETS TO ILLUSTRATE ZONES'
      : [
        '· EXAMPLE · NORMAL PATTERN (NOT A LIVE READING)',
        '· EXAMPLE · UNUSUAL PATTERN ILLUSTRATION (NOT A PREDICTION)',
        '· EXAMPLE · MISSING-DATA STORYBOARD (NOT AN OPERATIONAL OUTCOME)',
      ][S.sim];
    sceneTagEl.textContent = `Simulated scene · ${z.size || 0}/3 zones · ${S.sensors.size} modalities · not connected`;
    simEl.innerHTML = ['Normal', 'Unusual', 'Missing data'].map((t, k) => `<button type="button" data-sim="${k}" aria-pressed="${k === S.sim}" class="rounded-full border px-3 py-1 ${k === S.sim ? 'border-a-accent bg-a-accent-soft font-bold text-a-accent' : 'border-a-line text-a-muted'}">${esc(t)}</button>`).join('');

    /* Deterministic demo values — never Math.random, never implied live measurements. */
    const missing = S.sim === 2;
    const v = [1.9, 2.9, null][S.sim];
    const tmp = [42, 47, null][S.sim];
    const kw = [18.4, 21.0, null][S.sim];
    const cards = [];
    const pushCard = (label, value, warn, zone) => { cards.push([label, value, warn, zone]); };
    if (S.assets.has('chiller') || S.assets.has('pump')) {
      let vibLabel = 'Vibration (example)';
      let vibValue = missing ? 'No sample · missing' : `${v.toFixed(1)} mm/s`;
      let vibWarn = drift;
      const payload = S.simPayload;
      if (payload && payload.provenance === 'simulated' && Array.isArray(payload.points)) {
        vibLabel = 'Vibration (server example)';
        const pts = payload.points;
        const last = [...pts].reverse().find((p) => p && p.value != null);
        const unit = payload.unit || 'mm/s';
        if (payload.state === 'missing' || last == null) {
          vibValue = 'No sample · missing';
          vibWarn = false;
        } else {
          const n = Number(last.value);
          vibValue = Number.isFinite(n) ? `${n.toFixed(2)} ${unit}` : `${last.value} ${unit}`;
          vibWarn = payload.state === 'unusual';
        }
      } else if (S.simFetchError) {
        vibLabel = 'Vibration (local example)';
      }
      pushCard(vibLabel, vibValue, vibWarn, 2);
    }
    if (S.assets.has('chiller')) {
      pushCard('Chiller temp (example)', missing ? 'No sample · missing' : `${tmp.toFixed(0)} °C`, drift, 2);
    }
    if (S.assets.has('switch') || has('ct')) {
      pushCard('Phase imbalance (example)', missing ? 'No sample · missing' : `${(drift && S.assets.has('switch') ? 4.2 : 1.1).toFixed(1)} %`, drift && S.assets.has('switch') && !missing, 1);
    }
    if (S.assets.has('lift')) {
      pushCard('Lift door cycle (example)', missing ? 'No sample · missing' : '2.4 s', false, 1);
    }
    if (has('fp') && S.assets.has('pump')) {
      pushCard('Flow / pressure (example)', missing ? 'No sample · missing' : '41 L/s · 4.2 bar', false, 3);
    }
    if (S.assets.has('chiller')) {
      pushCard('Power (example)', missing ? 'No sample · missing' : `${kw.toFixed(1)} kW`, drift, 2);
    }
    let provText = 'Simulation · no data source connected · example values only';
    if (S.simPayload && S.simPayload.provenance === 'simulated') {
      const sl = S.simPayload.state_label || simStateName();
      const sc = S.simPayload.scenario_label || S.simPayload.scenario || 'example';
      provText = `Simulation · ${sc} · ${sl} · server seed · not connected · example values only`;
    } else if (S.simFetchError) {
      provText = 'Simulation · local example · API unavailable · not connected · example values only';
    }
    const provenance = `<p class="col-span-full rounded-lg border border-a-warn-line bg-a-warn-soft px-2 py-1.5 font-mono text-[0.68rem] font-bold uppercase tracking-wider text-a-warn">${esc(provText)}</p>`;
    readingsEl.innerHTML = (cards.length ? provenance : '') + cards.map((c) => `<button type="button" data-focus-zone="${c[3]}" aria-pressed="${S.focusZone === c[3]}" class="rounded-lg border p-2 text-left transition ${c[2] ? 'border-a-warn-line bg-a-warn-soft' : 'border-a-line bg-a-bg'} ${S.focusZone === c[3] ? 'ring-2 ring-a-accent' : ''}"><small class="block font-mono text-xs uppercase tracking-wider text-a-muted">${esc(c[0])}</small><b class="font-mono text-sm tabular-nums ${c[2] ? 'text-a-warn' : (missing ? 'text-a-muted' : 'text-a-ok')}">${esc(c[1])}</b><span class="mt-1 block font-mono text-[0.65rem] uppercase tracking-wider text-a-muted">Simulated</span></button>`).join('')
      || '<p class="col-span-full p-2 text-xs text-a-muted">Simulated example readings appear once you pick assets or load an example. They are not live measurements.</p>';
  }

  /* ---------- chip selectors & review ---------- */
  function renderChips() {
    document.getElementById('chip-assets').innerHTML = ASSETS.map((a) => chipHTML('assets', a[0], a[1])).join('');
    document.getElementById('chip-modes').innerHTML = [...S.assets].map((a) => `<div><p class="mb-1 text-xs font-semibold text-a-muted">${esc(ASSET_NAME[a])} · failure modes</p><div class="flex flex-wrap gap-2">${MODES[a].map((m) => chipHTML('modes', `${a}:${m}`, m.replace(/_/g, ' '))).join('')}</div></div>`).join('')
      || '<p class="text-xs text-a-muted">Pick at least one asset above to choose its failure modes.</p>';
    document.getElementById('chip-capture').innerHTML = CAPTURE.map((c) => chipHTML('capture', c[0], c[1])).join('');
    document.getElementById('chip-env').innerHTML = ENV.map((c) => chipHTML('env', c[0], c[1])).join('');
    document.getElementById('chip-sensors').innerHTML = SENSORS.map((c) => chipHTML('sensors', c[0], c[1])).join('');
    document.getElementById('chip-in').innerHTML = INS.map((k) => chipHTML('inp', k, k)).join('');
    document.getElementById('chip-out').innerHTML = OUTS.map((k) => chipHTML('out', k, k)).join('');
  }

  function missingItems() {
    const f = form.elements;
    const m = [];
    if (!f.role.value.trim()) m.push('role');
    if (!f.decision_goal.value.trim()) m.push('decision goal');
    if (!S.assets.size && !f.free_assets.value.trim()) m.push('asset');
    /* D02: "Not sure yet" / unknown protocol is a valid planning choice — no technical fields required */
    if (!S.out.size && !f.output.value.trim()) m.push('data out');
    return m;
  }

  function renderReview() {
    const f = form.elements;
    const miss = missingItems();
    reviewSummaryEl.innerHTML = `
      <ul class="space-y-1 text-sm text-a-text">
        <li><b>${esc(f.role.value || '—')}</b> · ${esc(f.decision_goal.value || '—')}</li>
        <li>${S.assets.size} plant zone asset(s) · ${S.modes.size} failure mode(s)</li>
        <li>${S.sensors.size} sensor modalities · ${S.inp.size} inputs · ${S.out.size} outputs</li>
      </ul>
      ${miss.length
        ? `<p class="rounded-xl border border-a-warn-line bg-a-warn-soft p-3 text-sm text-a-warn">Optional context not yet filled: ${esc(miss.join(', '))}.</p>`
        : '<p class="rounded-xl border border-a-line bg-a-accent-soft p-3 text-sm text-a-accent">Planning context looks complete. Use Normal / Unusual / Missing data above the simulated scene to explore example HUD states — not live equipment.</p>'}`;
  }

  /* ---------- wiring preview & detail ---------- */
  function nodeHTML(id, title, sub) {
    const sel = S.sel === id;
    return `<button type="button" data-node="${esc(id)}" aria-pressed="${sel}" class="w-full rounded-xl border p-2 text-left text-sm ${sel ? 'border-a-accent bg-a-accent-soft' : 'border-a-line bg-a-bg'}"><b class="block text-a-text">${esc(title)}</b><span class="font-mono text-xs text-a-muted">${esc(sub)}</span></button>`;
  }

  function renderWiring() {
    const ins = [...S.inp];
    const outs = [...S.out];
    const arrow = '<div class="flex items-center justify-center px-1 font-mono text-lg text-a-accent" aria-hidden="true">-</div>';
    const fusion = [...S.sensors].map((k) => SNAME[k]).slice(0, 4).join(' + ') || 'No sensors yet';
    wiringEl.innerHTML = `<div class="grid items-center gap-2 md:grid-cols-[1fr_auto_1fr_auto_1fr]">
      <div class="space-y-2"><p class="font-mono text-xs uppercase tracking-wider text-a-muted">Data in</p>${ins.map((k) => nodeHTML(k, k, PROTO[k].port)).join('') || '<p class="text-xs text-a-muted">Choose inputs in step 4.</p>'}</div>
      ${arrow}
      <div class="space-y-2"><p class="font-mono text-xs uppercase tracking-wider text-a-muted">Processing</p>${nodeHTML('edge', 'Edge gateway (planned)', 'example buffering · not running')}${nodeHTML('fusion', 'Detector (planned)', `example inputs: ${fusion}`)}${nodeHTML('rules', 'Alert rules (planned)', `${S.modes.size} modes · example only`)}</div>
      ${arrow}
      <div class="space-y-2"><p class="font-mono text-xs uppercase tracking-wider text-a-muted">Data out</p>${outs.map((k) => nodeHTML(k, k, PROTO[k].port)).join('') || '<p class="text-xs text-a-muted">Choose outputs in step 4.</p>'}</div>
    </div>`;
  }

  function renderDetail() {
    const id = S.sel;
    if (!id) {
      detailEl.className = 'mt-3 rounded-xl border border-a-line bg-a-s2 p-3 text-sm text-a-muted';
      detailEl.textContent = 'Select a node to see port, rate, data schema and adapter config.';
      return;
    }
    const p = PROTO[id];
    let t;
    let body;
    let cfg;
    if (p) {
      t = id;
      body = `<b>${p.d === 'in' ? 'Source' : 'Target'}:</b> ${esc(p.src || p.tgt)}<br><b>Port:</b> <span class="font-mono">${esc(p.port)}</span>${p.rate ? ` · <b>Rate:</b> ${esc(p.rate)}` : ''}<br>${esc(p.desc)}`;
      cfg = p.cfg;
    } else if (id === 'edge') {
      t = 'Edge gateway (planned example)';
      body = 'Illustrative site gateway capabilities only. This planning screen does not buffer, timestamp, normalise, or judge sensor health.';
      cfg = '# example only — not applied\nbuffer: planned\nflatline_detect: planned\nunits: planned';
    } else if (id === 'fusion') {
      t = 'Detector (planned example)';
      body = `Example inputs: ${esc([...S.sensors].map((k) => SNAME[k]).join(', ') || '—')}. Multi-sensor fusion and load-adjusted baselines are not running here; a person would still review any future model output.`;
      cfg = '# example only — not applied\nbaseline: planned\nfusion: not active\nconfidence: not reported';
    } else {
      t = 'Alert rules (planned example)';
      body = `Example failure-mode labels: ${esc([...S.modes].map((m) => m.split(':')[1].replace(/_/g, ' ')).join(', ') || '—')}. No alert is evaluated or dispatched from this screen.`;
      cfg = '# example only — not applied\nrequire_sustained_cycles: planned\nignore_startup_transient: planned';
    }
    detailEl.className = 'mt-3 rounded-xl border border-a-accent bg-a-s2 p-3 text-sm text-a-text';
    detailEl.innerHTML = `<p class="font-display font-bold">${esc(t)}</p><p class="mt-1 text-a-muted">${body}</p><pre class="mt-2 overflow-auto rounded-lg bg-a-surface p-2 font-mono text-xs text-a-text">${esc(cfg)}</pre>`;
  }

  /* ---------- System Context JSON ---------- */
  function buildContextJSON() {
    const f = form.elements;
    const slug = (f.role.value || 'detector').toLowerCase().replace(/[^a-z0-9]+/g, '_').slice(0, 18) || 'detector';
    const sensorMap = { lift: ['vib'], switch: ['thermal', 'ct'], chiller: ['vib', 'vfd', 'bms'], pump: ['vib', 'vfd', 'fp'] };
    const byAsset = [...S.assets].map((a) => ({
      asset_type: ASSET_NAME[a],
      failure_modes: [...S.modes].filter((m) => m.startsWith(`${a}:`)).map((m) => m.split(':')[1]),
      sensors_required: [...S.sensors].filter((k) => sensorMap[a].includes(k)).map((k) => SNAME[k]),
    }));
    if (!byAsset.length && f.free_assets.value.trim()) {
      byAsset.push({ asset_type: f.free_assets.value.trim().split(/[,.;]/)[0].trim(), observable: f.observable.value.trim() || null });
    }
    return {
      detector_id: `${slug}_v1`,
      persona: {
        role: f.role.value || null,
        domain: f.industry.options[f.industry.selectedIndex]?.text || f.industry.value,
        primary_goal: f.decision_goal.value || null,
        kpi: f.kpi.value || null,
      },
      monitored_assets: byAsset,
      environment: {
        capture: [...S.capture].map((k) => CAPTURE.find((c) => c[0] === k)?.[1]).filter(Boolean),
        locations: [...S.env].map((k) => ENV.find((c) => c[0] === k)?.[1]).filter(Boolean),
        conditions: f.conditions.value || null,
      },
      data_io_pipeline: {
        inbound_protocols: [...S.inp].map((k) => ({ protocol: k, source: PROTO[k].src, port: PROTO[k].port, rate: PROTO[k].rate })),
        outbound_actions: [...S.out].map((k) => ({ protocol: k, target: PROTO[k].tgt, port: PROTO[k].port })),
      },
      hud_design_directives: {
        layout_mode: 'Triage & Condition-Based Maintenance',
        primary_widgets: [
          'Example asset health matrix (planning)',
          ...(S.sensors.has('thermal') ? ['Example thermal/RGB split (not measured temperature)'] : []),
          ...(S.sensors.has('vib') ? ['Example vibration / current sparklines (not live)'] : []),
          'Example work-order hand-off (not dispatched)',
        ],
      },
    };
  }

  function colorJSON(s) {
    return esc(s)
      .replace(/&quot;([^&]+)&quot;:/g, '<span class="k">&quot;$1&quot;</span>:')
      .replace(/: &quot;([^&]*)&quot;/g, ': <span class="s">&quot;$1&quot;</span>');
  }

  /* ---------- contract preview + step management ---------- */
  function renderPreview() {
    const f = form.elements;
    const modality = f.data_modality.value;
    const mc = modalityConfig(modality);
    const protocol = f.protocol.value === 'custom' ? f.protocol_custom.value : f.protocol.value;
    const source = f.source.value || ([...S.inp].join(', ') || 'Unspecified source');

    document.querySelector('#wire-in').textContent = `${source} · ${protocol || 'protocol unknown'} · planned`;
    document.querySelector('#wire-process').textContent = `${f.decision_goal.value || 'Detector goal not specified'} · planned`;
    document.querySelector('#wire-out').textContent = f.output.value || ([...S.out].join(', ') || 'Unknown · planned');
    document.querySelector('#hud-summary').textContent = f.hud_requirements.value
      || `For ${f.reviewer.value || 'the intended reviewer'}: support “${f.decision_goal.value || 'the decision goal'}”${f.kpi.value ? ` and improve ${f.kpi.value}` : ''} using ${mc.summaryPhrase}${isTelemetry(modality) && f.sampling.value ? `; show ${f.sampling.value}` : ''}.`;
    document.querySelector('#protocol-hint').textContent = mc.hint;
    const list = document.querySelector('#hud-widgets');
    list.replaceChildren(...mc.widgets.map((item) => {
      const li = document.createElement('li');
      li.textContent = item;
      return li;
    }));
    const pm = previewModel.value;
    document.querySelector('#quick-model-label').textContent = pm === 'claude' ? 'Claude Sonnet 5.5 · simulated, not called' : 'No model · layout only';
    document.querySelector('#quick-hud-title').textContent = pm === 'claude' ? 'Your Claude-style HUD preview' : 'Your detector HUD';
    document.querySelector('#quick-hud-description').textContent = f.decision_goal.value || 'Describe a goal or choose an example to see a sample layout.';

    renderChips();
    renderReview();
    updateScene();
    renderWiring();
    renderDetail();
    const rawJson = JSON.stringify(buildContextJSON(), null, 2);
    jsonEl.innerHTML = colorJSON(rawJson);
    jsonMetaEl.textContent = `${rawJson.length} bytes · deterministic`;
  }

  const show = () => {
    panels.forEach((p, i) => { p.hidden = i !== step; });
    stepBtns.forEach((b, i) => {
      if (i === step) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
      const label = TITLES[i].split('· ')[1];
      b.innerHTML = `<span class="font-mono text-xs">${i < step ? '✓' : `0${i + 1}`}</span> ${esc(label)}`;
    });
    document.querySelector('#back').disabled = step === 0;
    document.querySelector('#next').hidden = step === 4;
    renderPreview();
  };

  /* ---------- persistence ---------- */
  function collect() {
    const f = form.elements;
    const industry = f.industry.value;
    payload.pack = { id: industry, version: '1' };
    payload.persona = {
      role: f.role.value,
      industry,
      decision_goal: f.decision_goal.value,
      kpi: f.kpi.value ? { name: f.kpi.value, unit: 'user supplied', window: 'user supplied' } : null,
      reviewer: f.reviewer.value,
    };
    const assetId = payload.assets[0]?.id || crypto.randomUUID();
    const modality = f.data_modality.value;
    const mc = modalityConfig(modality);
    const protocol = f.protocol.value === 'custom' ? f.protocol_custom.value : f.protocol.value;
    const assetLabel = [...S.assets].map((k) => ASSET_NAME[k]).join(', ') || f.free_assets.value.trim() || 'Custom asset';
    payload.assets = [{
      id: assetId,
      type: assetLabel,
      failure_modes: [...S.modes],
      observables: [f.observable.value].filter(Boolean),
      exclusions: f.exclusions.value,
    }];
    payload.sources = [{
      id: payload.sources[0]?.id || crypto.randomUUID(),
      asset_ids: [assetId],
      type: f.source.value || [...S.inp].join(', ') || (S.sourceChoice === 'unknown' ? 'not decided yet' : ''),
      modality,
      protocol: protocol || 'unknown',
      conditions: f.conditions.value,
      sampling: f.sampling.value,
      capability_status: 'planned',
      connection_status: 'not_connected',
    }];
    payload.processing = [{
      asset_id: assetId,
      type: 'human_reviewed_detector',
      status: 'planned',
      hud_design_directives: {
        requirements: f.hud_requirements.value,
        layout_mode: mc.layoutMode,
        primary_widgets: mc.widgetKeys,
        status: 'planning_only',
      },
    }];
    payload.outputs = [{
      id: payload.outputs[0]?.id || crypto.randomUUID(),
      type: f.output.value || [...S.out].join(', '),
      owner: f.owner.value,
      approval: 'human',
      capability_status: 'planned',
    }];
    payload.review = { confirmed_by_user: f.confirmed.checked };
    const sourceChoiceId = S.sourceChoice || 'unknown';
    const connectorPlan = sourceChoiceId === 'mqtt_tls'
      ? { id: 'mqtt_tls', status: 'planned', connected: false, accepts_credentials: false }
      : sourceChoiceId === 'https_json'
        ? { id: 'https_json', status: 'planned', connected: false, accepts_credentials: false }
        : sourceChoiceId === 'unknown'
          ? { id: null, status: 'unknown', connected: false, accepts_credentials: false }
          : { id: sourceChoiceId, status: 'planned', connected: false, accepts_credentials: false };
    payload.extensions = {
      selected_assets: [...S.assets],
      selected_modes: [...S.modes],
      capture: [...S.capture],
      env: [...S.env],
      sensors: [...S.sensors],
      inbound: [...S.inp],
      outbound: [...S.out],
      free_assets: f.free_assets.value,
      free_io: f.free_io.value,
      preview_model: previewModel.value,
      sim: S.sim,
      source_choice: sourceChoiceId,
      connector_plan: connectorPlan,
      recipe: compatibleRecipe(),
    };
    return payload;
  }

  function recipeModality(key) {
    const server = recipesByKey.get(key);
    return server ? server.modality : (RECIPE_MODALITIES[key] || '');
  }

  function compatibleRecipe() {
    const f = form.elements;
    const key = (f.project_recipe ? f.project_recipe.value : S.recipe) || '';
    if (!key) return '';
    return recipeModality(key) === f.project_modality.value ? key : '';
  }

  function syncRecipeOptions() {
    const f = form.elements;
    if (!f.project_recipe) return;
    const mod = f.project_modality.value;
    let current = f.project_recipe.value || S.recipe || '';
    [...f.project_recipe.options].forEach((opt) => {
      if (!opt.value) { opt.hidden = false; opt.disabled = false; return; }
      const matches = recipeModality(opt.value) === mod;
      opt.hidden = !matches;
      opt.disabled = !matches;
    });
    if (current && recipeModality(current) !== mod) current = '';
    f.project_recipe.value = current;
    S.recipe = current;
  }

  function collectProject() {
    const f = form.elements;
    return {
      name: f.project_name.value,
      modality: f.project_modality.value,
      custom_modality: f.project_custom_modality.value,
      task: f.project_task.value,
      labels: f.project_labels.value.split(',').map((label) => label.trim()).filter(Boolean),
      recipe: compatibleRecipe(),
    };
  }

  function hydrate(saved, project = {}) {
    const f = form.elements;
    const persona = saved.persona || {};
    const asset = saved.assets?.[0] || {};
    const source = saved.sources?.[0] || {};
    const output = saved.outputs?.[0] || {};
    const hud = saved.processing?.[0]?.hud_design_directives || {};
    const ext = saved.extensions || {};
    for (const [key, value] of Object.entries({
      role: persona.role,
      industry: persona.industry || saved.pack?.id,
      decision_goal: persona.decision_goal,
      kpi: typeof persona.kpi === 'object' ? persona.kpi?.name : persona.kpi,
      reviewer: persona.reviewer,
      asset_type: asset.type,
      observable: asset.observables?.[0],
      exclusions: asset.exclusions,
      conditions: source.conditions,
      source: source.type,
      protocol: source.protocol,
      sampling: source.sampling,
      data_modality: source.modality,
      hud_requirements: hud.requirements,
      output: output.type,
      owner: output.owner,
      free_assets: ext.free_assets,
      free_io: ext.free_io,
      project_name: project.name,
      project_modality: project.modality,
      project_custom_modality: project.custom_modality,
      project_task: project.task,
      project_labels: Array.isArray(project.labels) ? project.labels.join(', ') : project.labels,
      project_recipe: project.recipe || ext.recipe || '',
    })) {
      if (value !== undefined && value !== null && f[key]) {
        if (key === 'protocol' && !Array.from(f.protocol.options).some((option) => option.value === value)) {
          f.protocol.value = 'custom';
          f.protocol_custom.value = value;
        } else {
          f[key].value = value;
        }
      }
    }
    S.recipe = compatibleRecipe();
    syncRecipeOptions();
    if (ext.preview_model && previewModel) previewModel.value = ext.preview_model;
    if (Array.isArray(ext.selected_assets)) S.assets = new Set(ext.selected_assets);
    if (Array.isArray(ext.selected_modes)) S.modes = new Set(ext.selected_modes);
    else if (Array.isArray(asset.failure_modes)) S.modes = new Set(asset.failure_modes);
    if (Array.isArray(ext.capture)) S.capture = new Set(ext.capture);
    if (Array.isArray(ext.env)) S.env = new Set(ext.env);
    if (Array.isArray(ext.sensors)) S.sensors = new Set(ext.sensors);
    if (Array.isArray(ext.inbound)) S.inp = new Set(ext.inbound);
    if (Array.isArray(ext.outbound)) S.out = new Set(ext.outbound);
    if (typeof ext.sim === 'number') S.sim = ext.sim;
    if (!S.assets.size && !S.sensors.size) {
      extract([persona.decision_goal, asset.type, asset.observables?.[0], source.type, source.conditions, output.type].filter(Boolean).join(' '));
    }
    f.confirmed.checked = saved.review?.confirmed_by_user === true;
    /* resume plain source choice (D02) — planning only; prefer saved source_choice */
    let resumeId = (ext.source_choice && SOURCE_PLAIN_BY_ID[ext.source_choice])
      ? ext.source_choice
      : null;
    if (!resumeId) {
      const proto = (f.protocol && f.protocol.value) || '';
      const custom = ((f.protocol_custom && f.protocol_custom.value) || '').trim().toLowerCase();
      resumeId = 'unknown';
      if (proto === 'MQTT/MQTTS') resumeId = 'mqtt_tls';
      else if (proto === 'RTSP') resumeId = 'camera';
      else if (proto in { 'Modbus TCP':1, 'Modbus RTU':1, 'BACnet/IP':1, 'BACnet MS/TP':1, 'OPC UA':1 }) resumeId = 'building_meters';
      else if (proto === 'custom' && custom.includes('https')) resumeId = 'https_json';
      else if (proto === 'custom' || proto === 'LoRaWAN' || proto === 'BLE') resumeId = 'other';
      else if (proto && proto !== 'unknown') resumeId = 'other';
    }
    S.recipe = project.recipe || ext.recipe || (f.project_recipe ? f.project_recipe.value : '');
    syncRecipeOptions();
    applySourceChoice(resumeId, { render: false });
    show();
    refreshSimulation();
  }

  async function request(url, method = 'GET', data) {
    const options = { method, headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, credentials: 'same-origin' };
    if (data !== undefined) options.body = JSON.stringify(data);
    const r = await fetch(url, options);
    const j = await r.json();
    if (!r.ok) {
      const err = new Error(j.error || `Request failed (${r.status})`);
      err.status = r.status;
      throw err;
    }
    return j;
  }

  function showFinalizedControls(finalized) {
    S.finalizedDraft = finalized;
    if (reviseBtn) reviseBtn.hidden = !finalized;
    if (reviseHelp) reviseHelp.hidden = !finalized;
  }

  async function reviseDraft(targetId, targetRevision) {
    if (!targetId) return;
    try {
      const out = await request(`${api}/${targetId}`, 'POST', { revision: targetRevision, action: 'revise' });
      draftId = out.draft.id;
      revision = out.draft.revision;
      payload = out.draft.payload;
      showFinalizedControls(null);
      if (finalizedBar) finalizedBar.hidden = true;
      if (openProjectLink) openProjectLink.hidden = true;
      hydrate(payload, out.draft.project_details || {});
      say('Started a new editable draft from your finalized specification. Existing projects and approved models were not changed.');
    } catch (e) {
      say(e.message);
    }
  }

  async function save(action = 'save') {
    try {
      if (action === 'finalize' && !form.reportValidity()) return;
      collect();
      const project=collectProject();
      if (!draftId) {
        const created = await request(api, 'POST', { payload, project });
        draftId = created.draft.id;
        revision = created.draft.revision;
        if (action === 'save') {
          say('Draft saved.');
          return;
        }
      }
      const data = { revision, payload, project, action };
      const out = await request(`${api}/${draftId}`, 'POST', data);
      revision = out.draft.revision;
      if (action === 'finalize') {
        say(`Project “${out.project.name}” created and linked to confirmed specification revision ${out.finalized_revision}. This is a planning artifact only.`);
        if (openProjectLink && out.project?.id) {
          openProjectLink.href = `/detectors#project=${out.project.id}`;
          openProjectLink.hidden = false;
        }
        showFinalizedControls({ id: draftId, revision });
      } else {
        say('Draft saved. You can resume it from your saved drafts.');
      }
    } catch (e) {
      if (e && e.status === 409) {
        say(`${e.message} Reload the page to fetch the latest revision, or revise a finalized plan into a new draft.`);
      } else {
        say(e.message);
      }
    }
  }

  /* ---------- presets & example ---------- */
  function loadExample() {
    const f = form.elements;
    f.role.value = 'Operation & Maintenance Supervisor';
    f.industry.value = 'building_operations';
    f.decision_goal.value = 'Help a person notice unusual pump or chiller readings before deciding on maintenance';
    f.kpi.value = 'Unplanned downtime, hours per month';
    f.reviewer.value = 'O&M Supervisor';
    f.observable.value = 'Bearing vibration drift, thermal hotspots, and phase imbalance';
    f.exclusions.value = 'Startup surges and midday ambient heatwave peaks';
    f.data_modality.value = 'mixed';
    f.source.value = 'BMS, Modbus power meters, vibration pucks & thermal cameras';
    f.sampling.value = '1 Hz telemetry; 15 fps RTSP thermal/RGB';
    f.conditions.value = 'Plant room, electrical riser, basement pump room';
    f.protocol.value = 'Modbus TCP';
    f.protocol_custom.value = '';
    f.output.value = 'Operator HUD (planned) and CMMS hand-off (planned)';
    f.owner.value = 'Maintenance lead';
    f.hud_requirements.value = 'Planning example only: asset status board, illustrative thermal cues, example vibration trend, and a sample work queue — not live dispatch';
    f.project_name.value = 'Plant room early deterioration';
    f.project_modality.value = 'custom';
    f.project_custom_modality.value = 'Multi-sensor plant telemetry';
    f.project_task.value = 'Catch early chiller, pump, lift, and switchgear deterioration';
    f.project_labels.value = 'bearing_wear, thermal_hotspot, cavitation, phase_imbalance';
    S.assets = new Set(['lift', 'switch', 'chiller', 'pump']);
    S.modes = new Set(['lift:motor_overcurrent', 'switch:thermal_hotspot', 'switch:phase_imbalance', 'chiller:bearing_wear', 'chiller:motor_overheating', 'pump:bearing_wear', 'pump:cavitation']);
    S.sensors = new Set(['thermal', 'rgb', 'ct', 'vib', 'vfd', 'bms', 'fp']);
    S.capture = new Set(['bms', 'iot', 'fixed']);
    S.env = new Set(['plant', 'riser', 'base']);
    S.inp = new Set(['BACnet/IP', 'Modbus TCP', 'RTSP / ONVIF', 'MQTT']);
    S.out = new Set(['WebSockets (WSS)', 'REST webhook', 'Telegram / Slack / SMTP', 'InfluxDB / Timescale']);
    S.sim = 0;
    S.focusZone = null;
    S.sel = 'fusion';
    step = 4;
    show();
    say('Loaded O&M plant-room planning example. Use Normal / Unusual / Missing data to explore simulated HUD states — not live equipment.');
  }

  function applyPreset(kind) {
    const f = form.elements;
    const visual = kind === 'visual';
    const telemetry = kind === 'telemetry';
    if (visual) {
      f.decision_goal.value = 'Find visible defects in inspection images or video';
      f.data_modality.value = 'visual';
      f.project_modality.value = 'video';
      f.source.value = 'Inspection image/video · to be selected';
      f.output.value = 'Human-reviewed inspection queue';
      S.assets = new Set(['switch', 'pump']);
      S.modes = new Set(['switch:thermal_hotspot', 'pump:cavitation']);
      S.sensors = new Set(['rgb', 'thermal']);
      S.inp = new Set(['RTSP / ONVIF']);
      S.out = new Set(['WebSockets (WSS)']);
      document.querySelector('#quick-hud-title-value').textContent = 'Visual inspection review';
      document.querySelector('#quick-hud-status').textContent = 'Example finding · review';
    } else if (telemetry) {
      f.decision_goal.value = 'Flag unusual sensor readings and trends for human review';
      f.data_modality.value = 'time_series';
      f.project_modality.value = 'time_series';
      f.source.value = 'Sensor or meter · to be selected';
      f.output.value = 'Human-reviewed alert queue';
      S.assets = new Set(['chiller', 'pump']);
      S.modes = new Set(['chiller:bearing_wear', 'pump:bearing_wear']);
      S.sensors = new Set(['vib', 'ct', 'vfd']);
      S.inp = new Set(['Modbus TCP', 'MQTT']);
      S.out = new Set(['WebSockets (WSS)', 'InfluxDB / Timescale']);
      document.querySelector('#quick-hud-title-value').textContent = 'Sensor condition review';
      document.querySelector('#quick-hud-status').textContent = 'Trend check · review';
    } else {
      f.decision_goal.value = 'I am not sure yet — help me plan a detector';
      f.data_modality.value = 'unknown';
      document.querySelector('#quick-hud-title-value').textContent = 'Custom detector review';
      document.querySelector('#quick-hud-status').textContent = 'Needs setup';
    }
    f.hud_requirements.value = f.decision_goal.value;
    f.reviewer.value ||= 'Human reviewer';
    f.owner.value ||= 'Human reviewer';
    show();
  }

  /* ---------- event wiring ---------- */
  document.querySelector('#next').onclick = () => { if (step < 4) { step++; show(); } };
  document.querySelector('#back').onclick = () => { if (step > 0) { step--; show(); } };
  stepBtns.forEach((b) => { b.onclick = () => { step = Number(b.dataset.step); show(); }; });
  document.querySelector('#save').onclick = () => save('save');
  document.querySelector('#finalize').onclick = () => save('finalize');
  document.querySelector('#example').onclick = loadExample;
  document.querySelector('#suggest').onclick = () => {
    S.sensors.forEach((k) => { if (SUGGEST[k]) S.inp.add(SUGGEST[k]); });
    S.out.add('WebSockets (WSS)');
    if (form.elements.protocol.value === 'unknown' && S.inp.size) {
      const first = [...S.inp][0];
      const mapped = first === 'RTSP / ONVIF' ? 'RTSP' : first === 'MQTT' ? 'MQTT/MQTTS' : first;
      if (Array.from(form.elements.protocol.options).some((o) => o.value === mapped)) form.elements.protocol.value = mapped;
    }
    renderPreview();
  };
  document.querySelectorAll('[data-preset]').forEach((b) => b.addEventListener('click', () => applyPreset(b.dataset.preset)));
  if (previewModel) previewModel.addEventListener('change', renderPreview);

  document.addEventListener('click', (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.dataset.set) {
      const set = S[t.dataset.set];
      const k = t.dataset.key;
      if (set.has(k)) set.delete(k); else set.add(k);
      if (t.dataset.set === 'assets') {
        [...S.modes].forEach((m) => { if (!S.assets.has(m.split(':')[0])) S.modes.delete(m); });
        if (S.assets.has(k) && ![...S.modes].some((m) => m.startsWith(`${k}:`))) S.modes.add(`${k}:${MODES[k][0]}`);
      }
      renderPreview();
      return;
    }
    if (t.dataset.sim !== undefined) {
      S.sim = Number(t.dataset.sim);
      refreshSimulation();
      return;
    }
    if (t.dataset.sourceChoice !== undefined) {
      applySourceChoice(t.dataset.sourceChoice);
      return;
    }
    if (t.dataset.focusZone !== undefined) {
      const z = Number(t.dataset.focusZone);
      S.focusZone = S.focusZone === z ? null : z;
      updateScene();
      return;
    }
    if (t.dataset.node) {
      S.sel = t.dataset.node;
      renderWiring();
      renderDetail();
    }
  });

  function autoFillProjectName() {
    const f = form.elements;
    const role = f.role.value.trim();
    const goal = f.decision_goal.value.trim();
    if (!f.project_name.value.trim() && (role || goal)) {
      const prefix = role || goal.split(' ').slice(0, 3).join(' ');
      f.project_name.value = `${prefix} detector`.replace(/\s+/g, ' ').slice(0, 80);
    }
  }

  form.addEventListener('input', (event) => {
    const name = event.target.name;
    if (name === 'decision_goal' || name === 'free_assets' || name === 'free_io' || name === 'observable' || name === 'source') {
      extract(event.target.value);
    }
    if (name === 'role' || name === 'decision_goal') {
      autoFillProjectName();
    }
    renderPreview();
  });

  form.addEventListener('change', (event) => {
    if (event.target.name === 'data_modality') {
      const mapped = {numeric:'time_series',time_series:'time_series',visual:'image',mixed:'custom',other:'custom'}[event.target.value];
      if (mapped) form.elements.project_modality.value = mapped;
    }
    if (event.target.name === 'project_modality') {
      const customWrap = document.querySelector('[data-custom-modality]');
      if (customWrap) {
        const isCustom = event.target.value === 'custom';
        customWrap.hidden = !isCustom;
        if (!isCustom) form.elements.project_custom_modality.value = '';
      }
    }
    renderPreview();
  });


  function bindSourceChoiceKeyboard() {
    const group = document.getElementById('source-choices');
    if (!group) return;
    const buttons = () => [...group.querySelectorAll('[data-source-choice]')];
    group.addEventListener('keydown', (event) => {
      const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
      const delta = keys[event.key];
      if (!delta) return;
      const list = buttons();
      if (!list.length) return;
      event.preventDefault();
      const current = list.findIndex((b) => b.getAttribute('aria-checked') === 'true');
      const next = list[(Math.max(current, 0) + delta + list.length) % list.length];
      next.focus();
      applySourceChoice(next.getAttribute('data-source-choice'));
    });
  }

  bindSourceChoiceKeyboard();
  buildScene();
  applySourceChoice(S.sourceChoice || 'unknown', { render: false });
  refreshSimulation(); /* seed HUD from GET /api/detector-discovery/simulation */
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    setInterval(updateScene, 2000); /* visual tick only — does not re-fetch simulation */
  }

  (async () => {
    try {
      const data = await request(api, 'GET');
      const existing = data.drafts.find((d) => d.status === 'editing');
      if (existing) {
        draftId = existing.id;
        revision = existing.revision;
        payload = existing.payload;
        hydrate(payload,existing.project_details||{});
        say('Resumed your saved draft.');
        refreshSimulation();
        return;
      }
    } catch (e) {
      say(e.message);
    }
    show();
  })();
})();
