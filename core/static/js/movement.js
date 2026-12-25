/* PASO movement intelligence panel (M1).
 *
 * Shared by Studio (videos.html) and the Testing demo. The page provides a host:
 *   window.MovementHost = {
 *     time()            -> current time (s)
 *     duration()        -> clip duration (s)
 *     seek(t)           -> jump to time t
 *     colors()          -> {lead, follow, idx: [c0, c1, c2, c3]}
 *     onExport(llm)     -> export the analysis (full JSON, or compact AI context)
 *     redraw()          -> redraw the video/skeleton canvas (overlay toggles changed)
 *   }
 * and calls setMovementData(result) with a paso.movement.v1 analysis.
 * Element ids used: movementDancer, movementMetric, movementReadout, movementStatus,
 * movementCanvas, movementSummary, movementEvents, movementEventFilter,
 * ovFeet, ovHip, ovEvents.
 */

let movementData = null;
let movementGraphCache = null;
let movementGraphGeom = null;
const movementOverlays = { feet: false, hip: false, events: true };

const MOVEMENT_METRIC_GROUPS = [
  ['Rhythm & steps', [
    ['activity', 'Movement intensity'], ['centre.speed', 'Hip speed'], ['vertical.hip', 'Vertical bounce'],
  ]],
  ['Weight & support (estimates)', [
    ['weight.left_proxy', 'Weight shift L/R'], ['support.left', 'Supporting leg'],
  ]],
  ['Feet', [
    ['foot.left.speed', 'Left foot speed'], ['foot.right.speed', 'Right foot speed'],
    ['foot.left.rel_x', 'Left foot vs hips'], ['foot.right.rel_x', 'Right foot vs hips'],
    ['foot.left.x', 'Left foot path (horizontal)'], ['foot.right.x', 'Right foot path (horizontal)'],
    ['foot.left.y', 'Left foot height'], ['foot.right.y', 'Right foot height'],
    ['foot.left.orientation', 'Left foot direction'], ['foot.right.orientation', 'Right foot direction'],
  ]],
  ['Joint angles', [
    ['angle.left_knee', 'L knee'], ['angle.right_knee', 'R knee'], ['angle.left_hip', 'L hip'], ['angle.right_hip', 'R hip'],
    ['angle.left_elbow', 'L elbow'], ['angle.right_elbow', 'R elbow'], ['angle.left_shoulder', 'L shoulder'], ['angle.right_shoulder', 'R shoulder'],
  ]],
  ['Angular velocity', [
    ['angvel.left_knee', 'L knee'], ['angvel.right_knee', 'R knee'], ['angvel.left_hip', 'L hip'], ['angvel.right_hip', 'R hip'],
    ['angvel.left_elbow', 'L elbow'], ['angvel.right_elbow', 'R elbow'], ['angvel.left_shoulder', 'L shoulder'], ['angvel.right_shoulder', 'R shoulder'],
  ]],
  ['Shoulders, hips & posture', [
    ['shoulder.tilt', 'Shoulder tilt'], ['pelvis.tilt', 'Hip (pelvis) tilt'], ['torso.inclination', 'Torso lean'],
    ['shoulder.facing_cos', 'Facing camera (shoulders)'], ['pelvis.facing_cos', 'Facing camera (hips)'],
    ['twist.shoulder_minus_pelvis', 'Torso twist (estimate)'],
  ]],
  ['Isolations', [
    ['isolation.hip.x', 'Hip sway'], ['isolation.hip.tilt', 'Hip tilt'], ['isolation.chest.x', 'Chest (side)'],
    ['isolation.chest.y', 'Chest (up/down)'], ['isolation.shoulder.tilt', 'Shoulders'], ['isolation.head.x', 'Head'],
  ]],
  ['Arms', [
    ['arm.left.y', 'L wrist height'], ['arm.right.y', 'R wrist height'], ['arm.left.x', 'L wrist (side)'], ['arm.right.x', 'R wrist (side)'],
    ['arm.left.speed', 'L wrist speed'], ['arm.right.speed', 'R wrist speed'],
  ]],
  ['Partner', [
    ['pair.distance', 'Partner distance'], ['pair.offset_x', 'Relative position (side)'],
    ['pair.facing_diff', 'Relative facing (estimate)'], ['pair.sync', 'Movement sync'],
  ]],
];

const UNIT_LABEL = { 'BU': 'body units', 'BU/s': 'body units/s', 'deg': '°', 'deg/s': '°/s', 'ratio': '', 'cos': '', 'r': 'r' };
const EVENT_LABEL = { step: 'Step', tap: 'Tap', pivot: 'Pivot', turn: 'Turn', pause: 'Pause', facing_change: 'Facing change', segment_boundary: 'Segment' };

function _mh() { return window.MovementHost; }

function _esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function fmtTime(t) {
  const m = Math.floor(t / 60), s = t - m * 60;
  return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2);
}

function resetMovement() {
  movementData = null;
  movementGraphCache = null;
  movementGraphGeom = null;
  ['movementSummary', 'movementEvents', 'movementReadout', 'movementStatus'].forEach(id => {
    const el = document.getElementById(id); if (el) el.innerHTML = '';
  });
}

function setMovementData(data) {
  movementData = data;
  populateMovementSelectors();
  drawMovementGraph();
  renderMovementSummary();
  renderMovementEvents();
  const st = document.getElementById('movementStatus');
  if (st) {
    const flags = (data.quality && data.quality.flags || []).filter(f => f !== 'no_foot_landmarks_heel_toe');
    st.textContent = flags.length ? 'Data notes: ' + flags.map(f => f.replace(/_/g, ' ')).join('; ') : '';
  }
}

function dancerColor(d) {
  const c = _mh().colors();
  if (d.role === 'lead') return c.lead;
  if (d.role === 'follow') return c.follow;
  return c.idx[d.index] || '#cc66ff';
}

function dancerName(d) {
  if (d.role) return d.role.charAt(0).toUpperCase() + d.role.slice(1);
  return 'Dancer ' + (d.index + 1);
}

function populateMovementSelectors() {
  const ds = document.getElementById('movementDancer');
  const prevD = ds.value;
  let html = '';
  if (movementData.dancers.length > 1) html += '<option value="both">Both</option>';
  movementData.dancers.forEach(d => { html += `<option value="${d.index}">${_esc(dancerName(d))}</option>`; });
  ds.innerHTML = html;
  if (prevD && [...ds.options].some(o => o.value === prevD)) ds.value = prevD;

  const ms = document.getElementById('movementMetric');
  const prevM = ms.value || 'activity';
  const avail = new Set();
  movementData.dancers.forEach(d => Object.keys(d.series || {}).forEach(k => avail.add(k)));
  const pair = movementData.pairs && movementData.pairs[0];
  if (pair && pair.series) Object.keys(pair.series).forEach(k => avail.add('pair.' + k));
  ms.innerHTML = MOVEMENT_METRIC_GROUPS.map(([group, items]) => {
    const opts = items.filter(([k]) => avail.has(k)).map(([k, label]) => `<option value="${k}">${label}</option>`).join('');
    return opts ? `<optgroup label="${group}">${opts}</optgroup>` : '';
  }).join('');
  ms.value = [...ms.options].some(o => o.value === prevM) ? prevM : 'activity';
}

function movementSeries(dancerIdx, key) {
  if (key.startsWith('pair.')) {
    const p = movementData.pairs && movementData.pairs[0];
    return p && p.series ? p.series[key.slice(5)] : null;
  }
  const d = movementData.dancers[dancerIdx];
  return d && d.series ? d.series[key] : null;
}

function plottedDancers() {
  const sel = document.getElementById('movementDancer').value;
  const key = document.getElementById('movementMetric').value;
  if (key.startsWith('pair.')) return [{ idx: 0, color: '#ff8800', name: 'Pair' }];
  const list = sel === 'both' || sel === '' ? movementData.dancers : [movementData.dancers[+sel]];
  return list.filter(Boolean).map(d => ({ idx: d.index, color: dancerColor(d), name: dancerName(d) }));
}

function visibleEvents() {
  const key = document.getElementById('movementMetric').value;
  const plots = plottedDancers();
  return movementData.events.filter(e => key.startsWith('pair.') || plots.some(p => p.idx === e.dancer));
}

function drawMovementGraph() {
  if (!movementData) return;
  const canvas = document.getElementById('movementCanvas');
  canvas.width = Math.max(200, canvas.parentElement.clientWidth - 16);
  canvas.height = 150;
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  const pad = { l: 44, r: 10, t: 10, b: 34 };
  const t = movementData.timeline.t;
  const maxTime = _mh().duration() || (t.length ? t[t.length - 1] : 60);
  const key = document.getElementById('movementMetric').value;
  const plots = plottedDancers();
  const X = s => pad.l + (s / maxTime) * (w - pad.l - pad.r);

  let lo = Infinity, hi = -Infinity, unit = '', kind = '', desc = '';
  plots.forEach(p => {
    const s = movementSeries(p.idx, key);
    if (!s) return;
    unit = s.unit; kind = s.kind; desc = s.description;
    s.values.forEach(v => { if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
  });
  if (unit === 'ratio') { lo = 0; hi = 1; }
  if (unit === 'cos' || unit === 'r') { lo = -1; hi = 1; }
  if (!isFinite(lo)) { lo = 0; hi = 1; }
  if (hi - lo < 1e-6) hi = lo + 1;
  const span = hi - lo; lo -= span * 0.05; hi += span * 0.05;
  const Y = v => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b);

  ctx.fillStyle = 'rgba(0,0,0,0.3)';
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = 'rgba(255,255,255,0.1)';
  ctx.lineWidth = 0.5;
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (h - pad.t - pad.b) * i / 4;
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
  }

  const evs = visibleEvents();
  evs.forEach(e => {
    if ((e.type === 'turn' || e.type === 'pause') && e.t_end !== undefined) {
      ctx.fillStyle = e.type === 'turn' ? 'rgba(255,136,0,0.12)' : 'rgba(255,255,255,0.06)';
      ctx.fillRect(X(e.t), pad.t, Math.max(2, X(e.t_end) - X(e.t)), h - pad.t - pad.b);
    }
    if (e.type === 'segment_boundary') {
      ctx.strokeStyle = 'rgba(255,255,255,0.18)';
      ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(X(e.t), pad.t); ctx.lineTo(X(e.t), h - pad.b); ctx.stroke();
      ctx.setLineDash([]);
    }
  });

  plots.forEach(p => {
    const s = movementSeries(p.idx, key);
    if (!s) return;
    ctx.strokeStyle = p.color;
    ctx.lineWidth = 1.5;
    for (let i = 1; i < s.values.length; i++) {
      const a = s.values[i - 1], b = s.values[i];
      if (a === null || b === null) continue;
      const c = s.confidence ? Math.min(s.confidence[i - 1] ?? 0, s.confidence[i] ?? 0) : 1;
      ctx.globalAlpha = c >= 0.5 ? 0.9 : 0.25;
      ctx.beginPath(); ctx.moveTo(X(t[i - 1]), Y(a)); ctx.lineTo(X(t[i]), Y(b)); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  });

  // event strip: ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn
  const stripY = h - pad.b + 9;
  const markers = [];
  evs.forEach(e => {
    if (!['step', 'tap', 'pivot', 'turn'].includes(e.type)) return;
    const d = movementData.dancers[e.dancer];
    const x = X(e.t);
    ctx.fillStyle = d ? dancerColor(d) : '#fff';
    ctx.globalAlpha = e.reliable === false ? 0.3 : 0.9;
    if (e.type === 'step') {
      const up = e.data && e.data.foot === 'left';
      ctx.beginPath();
      ctx.moveTo(x, stripY + (up ? -4 : 4)); ctx.lineTo(x - 3, stripY); ctx.lineTo(x + 3, stripY);
      ctx.closePath(); ctx.fill();
    } else if (e.type === 'tap') {
      ctx.beginPath(); ctx.arc(x, stripY, 1.8, 0, Math.PI * 2); ctx.fill();
    } else if (e.type === 'pivot') {
      ctx.beginPath(); ctx.moveTo(x, stripY - 3); ctx.lineTo(x + 3, stripY); ctx.lineTo(x, stripY + 3); ctx.lineTo(x - 3, stripY);
      ctx.closePath(); ctx.fill();
    } else if (e.type === 'turn') {
      ctx.font = '10px sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('↻', x, stripY + 4);
    }
    ctx.globalAlpha = 1;
    markers.push({ x, t: e.t });
  });

  ctx.fillStyle = 'rgba(255,255,255,0.5)';
  ctx.font = '9px monospace';
  ctx.textAlign = 'center';
  const step = maxTime > 120 ? 30 : maxTime > 60 ? 15 : maxTime > 30 ? 10 : 5;
  for (let s = 0; s <= maxTime; s += step) ctx.fillText(s + 's', X(s), h - 4);
  ctx.textAlign = 'right';
  const fmt = v => Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2);
  ctx.fillText(fmt(hi), pad.l - 4, pad.t + 8);
  ctx.fillText(fmt(lo), pad.l - 4, h - pad.b);
  ctx.textAlign = 'left';
  ctx.fillText((UNIT_LABEL[unit] ?? unit) + (kind === 'inferred' ? ' · est.' : ''), 4, pad.t + (h - pad.t - pad.b) / 2);
  canvas.title = desc + (kind ? ' [' + kind + ']' : '') +
    '\nFaded line = low landmark confidence. ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn. Shaded = turn/pause.' +
    '\nClick a marker to jump to that event, or anywhere else to seek.';

  movementGraphCache = ctx.getImageData(0, 0, w, h);
  movementGraphGeom = { pad, maxTime, X, markers, stripY };
  drawMovementPlayhead();

  canvas.onclick = function (ev) {
    const rect = canvas.getBoundingClientRect();
    const x = (ev.clientX - rect.left) * (canvas.width / rect.width);
    const y = (ev.clientY - rect.top) * (canvas.height / rect.height);
    if (Math.abs(y - stripY) <= 9) {
      let best = null;
      markers.forEach(m => { if (Math.abs(m.x - x) <= 6 && (!best || Math.abs(m.x - x) < Math.abs(best.x - x))) best = m; });
      if (best) { _mh().seek(best.t); return; }
    }
    const tt = ((x - pad.l) / (w - pad.l - pad.r)) * maxTime;
    if (tt >= 0 && tt <= maxTime) _mh().seek(tt);
  };
}

function drawMovementPlayhead() {
  if (!movementGraphCache || !movementGraphGeom) return;
  const canvas = document.getElementById('movementCanvas');
  const ctx = canvas.getContext('2d');
  ctx.putImageData(movementGraphCache, 0, 0);
  const { pad, X } = movementGraphGeom;
  const now = _mh().time();
  const x = X(now);
  ctx.strokeStyle = '#ff4444';
  ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, canvas.height - pad.b); ctx.stroke();
  updateMovementReadout(now);
  highlightCurrentEvent(now);
}

function _timelineIndex(time) {
  const t = movementData.timeline.t;
  let lo = 0, hi = t.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (t[m] < time) lo = m + 1; else hi = m; }
  return lo;
}

function updateMovementReadout(time) {
  const el = document.getElementById('movementReadout');
  if (!movementData || !el || !movementData.timeline.t.length) return;
  const i = _timelineIndex(time);
  const key = document.getElementById('movementMetric').value;
  el.innerHTML = plottedDancers().map(p => {
    const s = movementSeries(p.idx, key);
    if (!s) return '';
    const v = s.values[i];
    const c = s.confidence ? s.confidence[i] : 1;
    const val = v === null ? '--' : (Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(2));
    return `<span style="color:${p.color}">${_esc(p.name)}: ${val}${c !== null && c < 0.5 && v !== null ? ' (low conf.)' : ''}</span>`;
  }).filter(Boolean).join(' &nbsp; ');
}

function describeEvent(e) {
  const d = e.data || {};
  const parts = [EVENT_LABEL[e.type] || e.type];
  if (d.foot) parts.push(d.foot === 'left' ? 'L' : 'R');
  if (e.type === 'step') {
    if (d.travelling) parts.push('travel'); else parts.push('in place');
    if (d.during_turn) parts.push('in turn');
  }
  if (e.type === 'turn') parts.push((d.rotation_deg || '') + '°' + (d.direction ? ' ' + d.direction : ''));
  if (e.type === 'pause' || e.type === 'turn') parts.push('(' + (e.t_end - e.t).toFixed(1) + 's)');
  if (e.type === 'segment_boundary') parts.push((d.reasons || [d.reason]).join(', ').replace(/_/g, ' '));
  return parts.join(' ');
}

function renderMovementEvents() {
  const box = document.getElementById('movementEvents');
  if (!box || !movementData) return;
  const filter = (document.getElementById('movementEventFilter') || {}).value || 'all';
  const evs = visibleEvents().filter(e => filter === 'all' ? e.type !== 'segment_boundary' : e.type === filter);
  if (!evs.length) { box.innerHTML = '<div class="angles-label" style="padding:4px">No events of this type.</div>'; return; }
  box.innerHTML = evs.map(e => {
    const idx = movementData.events.indexOf(e);
    const d = movementData.dancers[e.dancer];
    const col = d ? dancerColor(d) : 'rgba(255,255,255,0.85)';
    const who = d ? dancerName(d) : '';
    const unrel = e.reliable === false;
    return `<div class="angles-cell movement-event${unrel ? ' movement-event-low' : ''}" data-ev="${idx}" data-t="${e.t}" onclick="_mh().seek(${e.t})"
              title="${_esc(e.kind)}; confidence ${e.confidence}${unrel ? ' (low — treat with caution)' : ''}">
              <span class="angles-label">${fmtTime(e.t)}</span>
              <span style="color:${col}">${_esc(who)}</span>
              <span class="angles-value" style="color:${col}">${_esc(describeEvent(e))}${unrel ? ' ⚠' : ''}</span></div>`;
  }).join('');
}

function highlightCurrentEvent(time) {
  const box = document.getElementById('movementEvents');
  if (!box) return;
  let best = null, bestD = 0.3;
  box.querySelectorAll('.movement-event').forEach(el => {
    el.classList.remove('active');
    const d = Math.abs(parseFloat(el.dataset.t) - time);
    if (d < bestD) { bestD = d; best = el; }
  });
  if (best) best.classList.add('active');
}

function renderMovementSummary() {
  const box = document.getElementById('movementSummary');
  if (!movementData) { box.innerHTML = ''; return; }
  const n = (v, d = 2, suffix = '') => (v === null || v === undefined) ? '--' : (typeof v === 'number' ? (+v.toFixed(d)) + suffix : v + suffix);
  let html = '';
  movementData.dancers.forEach(d => {
    const s = d.summary || {};
    const q = d.quality || {};
    const iso = s.isolation_range || {};
    const sym = s.symmetry || {};
    const stab = s.stability || {};
    const flags = (q.flags || []).map(f => f.replace(/_/g, ' '));
    const rel = q.reliability || {};
    const weak = Object.entries(rel).filter(([, v]) => v !== 'ok').map(([k, v]) => k.replace(/_/g, ' ') + ': ' + v);
    const good = flags.length === 0;
    const pivots = movementData.events.filter(e => e.dancer === d.index && e.type === 'pivot').length;
    html += `<div class="angles-person"><div class="angles-person-label" style="color:${dancerColor(d)}">${_esc(dancerName(d))}` +
      ` <span class="angles-label" title="${_esc([...flags, ...weak].join('\n') || 'No data-quality issues detected')}">· data ${good ? 'good' : 'limited'}` +
      `${good ? '' : ' (' + flags.length + ' issue' + (flags.length > 1 ? 's' : '') + ')'} — hover for details</span></div>`;
    html += '<div class="angles-grid-inner">';
    [
      ['Steps', n(s.steps, 0)], ['Taps', n(s.taps, 0)], ['Pivots', String(pivots)],
      ['Turns', n(s.turns, 0) + (s.turn_rotation_deg ? ' (' + s.turn_rotation_deg + '°)' : '')],
      ['Steps/min', n(s.cadence_steps_per_min, 0)], ['Step length ×leg (est.)', n(s.step_length_leg_median)],
      ['Bounce range', n(s.vertical_range_bu)], ['Hip sway', n(iso.hip_x_bu)], ['Hip tilt', n(iso.hip_tilt_deg, 1, '°')],
      ['Shoulder isolation', n(iso.shoulder_tilt_deg, 1, '°')], ['Chest isolation', n(iso.chest_x_bu)], ['Head isolation', n(iso.head_x_bu)],
      ['Torso lean', n(s.torso_inclination_mean_deg, 1, '°')], ['Lean variation (est.)', n(stab.torso_inclination_sd_deg, 1, '°')],
      ['L/R symmetry (feet)', n(sym.ankle_path)], ['L/R symmetry (arms)', n(sym.wrist_path)],
      ['Smoothness (hips)', n((s.smoothness_ldlj || {}).hip_centre, 1)], ['Landmark confidence', n(q.mean_confidence)],
      ['Missing landmarks', q.missing_landmark_ratio !== undefined ? Math.round(q.missing_landmark_ratio * 100) + '%' : '--'],
      ['Visible in clip', q.coverage !== undefined ? Math.round(q.coverage * 100) + '%' : '--'],
    ].forEach(([label, val]) => { html += `<div class="angles-cell"><span class="angles-label">${label}</span><span class="angles-value" style="color:${dancerColor(d)}">${val}</span></div>`; });
    html += '</div></div>';
  });
  const p = movementData.pairs && movementData.pairs[0];
  if (p) {
    const s = p.summary;
    const W = 'rgba(255,255,255,0.85)';
    html += `<div class="angles-person"><div class="angles-person-label" style="color:${W}">Lead / follow</div><div class="angles-grid-inner">`;
    [['Movement correlation', n(s.activity_correlation)],
     ['Timing lag', s.activity_lag_sec === null ? '--' : Math.round(s.activity_lag_sec * 1000) + ' ms'],
     ['Step timing offset', s.step_timing_offset_ms_median === null ? '--' : s.step_timing_offset_ms_median + ' ms'],
     ['Distance (median)', n(s.distance_bu && s.distance_bu.median)],
     ['Distance range', s.distance_bu && s.distance_bu.min !== null ? n(s.distance_bu.min) + '–' + n(s.distance_bu.max) : '--'],
     ['Matched steps', n(s.matched_steps, 0)]]
      .forEach(([label, val]) => { html += `<div class="angles-cell"><span class="angles-label">${label}</span><span class="angles-value" style="color:${W}">${val}</span></div>`; });
    html += '</div></div>';
  }
  html += '<div class="angles-label" style="font-size:10px;margin-top:4px">Measured in the 2D video image; body units = torso length. Weight shift, support, facing, turns and pivots are estimates.</div>';
  box.innerHTML = html;
}

function setMovementOverlay(name, on) {
  movementOverlays[name] = !!on;
  if (_mh().redraw) _mh().redraw();
}

/* Draw enabled overlays on the pose canvas.
 * project(trackId, kpIndex, t) -> [x, y] canvas coords or null (host maps pose → canvas). */
function drawMovementOverlays(ctx, project, time) {
  if (!movementData) return;
  const dancers = movementData.dancers;
  const trail = (trackId, kps, color, width) => {
    const pts = [];
    for (let k = 0; k <= 45; k++) {
      const t = time - k / 30;
      if (t < 0) break;
      const ps = kps.map(i => project(trackId, i, t)).filter(Boolean);
      if (ps.length === kps.length) pts.push([ps.reduce((a, p) => a + p[0], 0) / ps.length, ps.reduce((a, p) => a + p[1], 0) / ps.length, k / 45]);
      else pts.push(null);
    }
    ctx.strokeStyle = color; ctx.lineWidth = width;
    for (let i = 1; i < pts.length; i++) {
      if (!pts[i] || !pts[i - 1]) continue;
      ctx.globalAlpha = Math.max(0.05, 1 - pts[i][2]) * 0.85;
      ctx.beginPath(); ctx.moveTo(pts[i - 1][0], pts[i - 1][1]); ctx.lineTo(pts[i][0], pts[i][1]); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  };
  dancers.forEach(d => {
    const col = dancerColor(d);
    if (movementOverlays.feet) { trail(d.track_id, [15], col, 2.5); trail(d.track_id, [16], col, 2.5); }
    if (movementOverlays.hip) trail(d.track_id, [11, 12], '#ffffff', 2);
  });
  if (movementOverlays.events) {
    movementData.events.forEach(e => {
      if (!['step', 'tap', 'pivot', 'turn', 'pause'].includes(e.type)) return;
      const end = e.t_end !== undefined ? e.t_end : e.t;
      const age = time < e.t ? (e.t - time) : (time > end ? time - end : 0);
      if (age > 0.35) return;
      const d = dancers[e.dancer];
      if (!d) return;
      const kp = e.data && e.data.foot ? (e.data.foot === 'left' ? 15 : 16) : 0;
      const p = project(d.track_id, kp, Math.min(Math.max(time, e.t), end));
      if (!p) return;
      const label = describeEvent(e) + (e.reliable === false ? ' ?' : '');
      ctx.globalAlpha = (1 - age / 0.35) * (e.reliable === false ? 0.5 : 1);
      ctx.font = 'bold 12px sans-serif';
      ctx.textAlign = 'center';
      const y = kp === 0 ? p[1] - 22 : p[1] + 22;
      const tw = ctx.measureText(label).width + 10;
      ctx.fillStyle = 'rgba(0,0,0,0.6)';
      ctx.fillRect(p[0] - tw / 2, y - 12, tw, 17);
      ctx.fillStyle = dancerColor(d);
      ctx.fillText(label, p[0], y);
      ctx.globalAlpha = 1;
    });
  }
}
