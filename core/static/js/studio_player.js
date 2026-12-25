/* PASO Studio Pro player: frame stepping, slow motion, A–B loop, mirror, keyboard shortcuts,
   timeline markers and notes, 1–8 count overlay and metronome from Musicality, compare.

   Host contract (videos.html):
     StudioPlayer.attach({videoId, title})   after the <video> gets its src
     StudioPlayer.detach()                   when the player closes
   Other modules can add buttons:  StudioPlayer.registerAction({id, label, title, run(ctx)})
   ctx = {videoId, t, range: {a, b} | null, player}
*/
(function () {
  'use strict';

  const SPEEDS = [0.1, 0.25, 0.5, 0.75, 1, 1.25, 1.5];
  const state = {
    videoId: null, player: null, wrapper: null, fps: 30, fpsSamples: [],
    a: null, b: null, loop: false, mirror: false, counts: true, click: false,
    markers: [], music: null, rafId: null, lastBeatIdx: -1, audioCtx: null, toastTimer: null,
  };
  const actions = [];
  const $ = (id) => document.getElementById(id);

  function fmt(t) {
    if (t == null || !isFinite(t)) return '–';
    const m = Math.floor(t / 60), s = t - m * 60;
    return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2);
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])); }

  // ── DOM ──────────────────────────────────────────────────────────────────
  function buildUi() {
    if ($('spBar')) return;
    const controls = document.querySelector('#videoModal .video-controls-bar');
    const wrapper = document.querySelector('#videoModal .video-wrapper');
    if (!controls || !wrapper) return;
    const bar = document.createElement('div');
    bar.className = 'sp-bar';
    bar.id = 'spBar';
    bar.innerHTML = `
      <button class="sp-btn" data-sp="back" title="Previous frame (← or ,)">◀︎|</button>
      <button class="sp-btn" data-sp="play" id="spPlay" title="Play / pause (Space)">▶︎</button>
      <button class="sp-btn" data-sp="fwd" title="Next frame (→ or .)">|▶︎</button>
      <span class="sp-time" id="spTime">0:00.00</span>
      <select class="pose-ctrl-select" id="spSpeed" title="Playback speed (- / =)">
        ${SPEEDS.map(s => `<option value="${s}" ${s === 1 ? 'selected' : ''}>${s}×</option>`).join('')}
      </select>
      <span class="pose-ctrl-sep">|</span>
      <button class="sp-btn" data-sp="a" id="spA" title="Set loop start A ([)">A</button>
      <button class="sp-btn" data-sp="b" id="spB" title="Set loop end B (])">B</button>
      <button class="sp-btn" data-sp="loop" id="spLoop" title="Loop A–B (L)">Loop</button>
      <button class="sp-btn" data-sp="clear" title="Clear A–B">✕</button>
      <span class="pose-ctrl-sep">|</span>
      <button class="sp-btn" data-sp="mirror" id="spMirror" title="Mirror video (M)">Mirror</button>
      <button class="sp-btn on" data-sp="counts" id="spCounts" title="1–8 count overlay from Musicality (C)">Counts</button>
      <button class="sp-btn" data-sp="click" id="spClick" title="Metronome click on the beat (K)">Click</button>
      <span class="pose-ctrl-sep">|</span>
      <button class="sp-btn" data-sp="note" title="Add a note at this moment (N)">+ Note</button>
      <input class="px-input px-hidden" id="spNoteInput" style="height:22px;font-size:11px;width:200px" placeholder="Note… (Enter to save, Esc to cancel)">
      <button class="sp-btn" data-sp="tag" title="Tag the A–B range (or this moment) as a move in My Repertoire (T)">Tag move</button>
      <select class="pose-ctrl-select px-hidden" id="spTagSelect" title="Move"></select>
      <button class="sp-btn px-hidden" id="spTagSave">Save tag</button>
      <button class="sp-btn" data-sp="coach" title="Ask the PASO Coach about this moment">Ask Coach</button>
      <span id="spActions" style="display:contents"></span>
      <button class="sp-btn" data-sp="compare" title="Compare with another video side by side">Compare</button>
      <span style="flex:1"></span>
      <span class="angles-label" id="spMusic"></span>
      <button class="sp-btn" data-sp="help" title="Keyboard shortcuts (?)">?</button>`;
    controls.insertAdjacentElement('afterend', bar);

    const count = document.createElement('div');
    count.className = 'sp-count px-hidden';
    count.id = 'spCount';
    wrapper.appendChild(count);

    const tl = document.createElement('canvas');
    tl.className = 'sp-timeline';
    tl.id = 'spTimeline';
    tl.title = 'Click to seek. Beats, sections, A–B loop and your markers.';
    wrapper.insertAdjacentElement('afterend', tl);
    const list = document.createElement('div');
    list.className = 'sp-markers';
    list.id = 'spMarkers';
    tl.insertAdjacentElement('afterend', list);

    bar.addEventListener('click', onBarClick);
    $('spSpeed').addEventListener('change', e => setSpeed(parseFloat(e.target.value)));
    $('spNoteInput').addEventListener('keydown', onNoteKey);
    tl.addEventListener('click', onTimelineClick);
    renderActions();
  }

  function renderActions() {
    const host = $('spActions');
    if (!host) return;
    host.innerHTML = actions.map(a => `<button class="sp-btn" data-action="${esc(a.id)}" title="${esc(a.title || '')}">${esc(a.label)}</button>`).join('');
  }

  function onBarClick(e) {
    const btn = e.target.closest('button');
    if (!btn) return;
    if (btn.dataset.action) {
      const a = actions.find(x => x.id === btn.dataset.action);
      if (a) a.run(context());
      return;
    }
    const cmd = btn.dataset.sp;
    const p = state.player;
    if (!p) return;
    ({
      back: () => step(-1), fwd: () => step(1), play: togglePlay,
      a: setA, b: setB, loop: toggleLoop, clear: clearRange,
      mirror: toggleMirror, counts: toggleCounts, click: toggleClick,
      note: startNote, compare: openCompare, help: toggleHelp, tag: startTag, coach: askCoach,
    }[cmd] || (() => {}))();
  }

  // ── Playback ─────────────────────────────────────────────────────────────
  function togglePlay() { const p = state.player; if (p.paused) p.play(); else p.pause(); }
  function step(frames) {
    const p = state.player;
    p.pause();
    const d = frames / (state.fps || 30);
    p.currentTime = Math.max(0, Math.min((p.duration || 1e9) - 0.001, p.currentTime + d));
  }
  function setSpeed(s) {
    state.player.playbackRate = s;
    if ($('spSpeed')) $('spSpeed').value = String(s);
    toast(s + '×');
  }
  function nudgeSpeed(dir) {
    const cur = state.player.playbackRate;
    let i = SPEEDS.findIndex(s => s >= cur - 1e-6);
    if (i < 0) i = SPEEDS.length - 1;
    i = Math.max(0, Math.min(SPEEDS.length - 1, i + dir));
    setSpeed(SPEEDS[i]);
  }
  function setA() { state.a = state.player.currentTime; if (state.b != null && state.b <= state.a) state.b = null; syncRangeUi(); toast('A ' + fmt(state.a)); }
  function setB() {
    const t = state.player.currentTime;
    if (state.a == null || t <= state.a) { toast('Set A before B'); return; }
    state.b = t; state.loop = true; syncRangeUi(); toast('Loop ' + fmt(state.a) + ' → ' + fmt(state.b));
  }
  function toggleLoop() {
    if (state.a == null || state.b == null) { toast('Set A and B first ([ and ])'); return; }
    state.loop = !state.loop; syncRangeUi();
  }
  function clearRange() { state.a = state.b = null; state.loop = false; syncRangeUi(); }
  function syncRangeUi() {
    $('spA').classList.toggle('on', state.a != null);
    $('spB').classList.toggle('on', state.b != null);
    $('spLoop').classList.toggle('on', state.loop);
    drawTimeline();
  }
  function toggleMirror() {
    state.mirror = !state.mirror;
    state.wrapper.classList.toggle('sp-mirror', state.mirror);
    $('spMirror').classList.toggle('on', state.mirror);
    toast(state.mirror ? 'Mirrored (learn facing the screen)' : 'Mirror off');
  }
  function toggleCounts() {
    state.counts = !state.counts;
    $('spCounts').classList.toggle('on', state.counts);
    if (state.counts && !state.music) toast('No Musicality analysis yet. Open Musicality to analyse this song.');
    updateCount();
  }
  function toggleClick() {
    if (!state.music) { toast('Metronome needs the beat grid. Analyse the song in Musicality first.'); return; }
    state.click = !state.click;
    $('spClick').classList.toggle('on', state.click);
    if (state.click && !state.audioCtx) {
      try { state.audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { state.click = false; }
    }
  }
  // ── Repertoire tagging and Coach ─────────────────────────────────────────
  let moveList = null;
  async function startTag() {
    state.player.pause();
    const sel = $('spTagSelect');
    if (!moveList) {
      try { const r = await fetch('/api/knowledge/moves'); moveList = r.ok ? (await r.json()).moves : []; } catch (e) { moveList = []; }
      sel.innerHTML = moveList.map(m => `<option value="${esc(m.key)}">${esc(m.title)}</option>`).join('');
    }
    if (!moveList.length) { toast('Move list unavailable'); return; }
    sel.classList.remove('px-hidden'); $('spTagSave').classList.remove('px-hidden');
    $('spTagSave').onclick = saveTag;
    toast(state.a != null && state.b != null ? 'Tagging ' + fmt(state.a) + '–' + fmt(state.b) : 'Tagging this moment (set A–B for a range)');
  }
  async function saveTag() {
    const sel = $('spTagSelect');
    const range = state.a != null && state.b != null;
    const body = {video_id: state.videoId, move_key: sel.value,
                  start_sec: range ? state.a : state.player.currentTime, end_sec: range ? state.b : null};
    const r = await fetch('/api/repertoire/instances', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    sel.classList.add('px-hidden'); $('spTagSave').classList.add('px-hidden');
    if (!r.ok) { toast(d.error || 'Could not tag the move'); return; }
    toast('Tagged in My Repertoire' + (d.move && d.move.added_to_library ? ' (added to your library)' : ''));
  }
  function askCoach() {
    window.location.href = '/coach?video=' + state.videoId + '&t=' + state.player.currentTime.toFixed(2);
  }
  function openCompare() { window.location.href = '/studio/compare?a=' + state.videoId; }
  function toggleHelp() {
    const ex = $('spHelp');
    if (ex) { ex.remove(); return; }
    const d = document.createElement('div');
    d.className = 'sp-help';
    d.id = 'spHelp';
    d.innerHTML = [
      ['Space', 'play / pause'], ['← →  , .', 'one frame back / forward'], ['Shift + ← →', 'one second'],
      ['- =', 'slower / faster'], ['[ ]', 'set A / B (B starts the loop)'], ['L', 'loop on / off'],
      ['M', 'mirror'], ['T', 'tag a move (Repertoire)'], ['C', 'count overlay'], ['K', 'metronome click'], ['N', 'note at this moment'],
      ['Home', 'jump to A (or start)'], ['?', 'this help'],
    ].map(([k, v]) => `<div><kbd>${k}</kbd>${v}</div>`).join('');
    state.wrapper.appendChild(d);
  }
  function toast(msg) {
    if (!state.wrapper) return;
    let t = $('spToast');
    if (!t) { t = document.createElement('div'); t.className = 'sp-toast'; t.id = 'spToast'; state.wrapper.appendChild(t); }
    t.textContent = msg;
    t.style.display = '';
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { t.style.display = 'none'; }, 1600);
  }

  // ── Markers ──────────────────────────────────────────────────────────────
  async function loadMarkers() {
    const vid = state.videoId;
    try {
      const r = await fetch('/api/videos/' + vid + '/markers');
      if (r.ok && vid === state.videoId) state.markers = (await r.json()).markers || [];
    } catch (e) { state.markers = []; }
    renderMarkers();
  }
  function startNote() {
    state.player.pause();
    const inp = $('spNoteInput');
    inp.classList.remove('px-hidden');
    inp.dataset.t = state.player.currentTime;
    inp.value = '';
    inp.focus();
  }
  async function onNoteKey(e) {
    e.stopPropagation();
    const inp = e.target;
    if (e.key === 'Escape') { inp.classList.add('px-hidden'); return; }
    if (e.key !== 'Enter') return;
    const text = inp.value.trim();
    inp.classList.add('px-hidden');
    if (!text) return;
    const t = parseFloat(inp.dataset.t);
    const body = {t_sec: t, label: text.slice(0, 120), note: text.length > 120 ? text : null, kind: 'note'};
    if (state.a != null && state.b != null && t >= state.a && t <= state.b) { body.t_sec = state.a; body.t_end_sec = state.b; body.kind = 'loop'; }
    await addMarker(body);
  }
  async function addMarker(body) {
    const r = await fetch('/api/videos/' + state.videoId + '/markers', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { toast(data.error || 'Could not save the note'); return null; }
    state.markers.push(data);
    state.markers.sort((x, y) => x.t_sec - y.t_sec);
    renderMarkers();
    toast('Saved');
    return data;
  }
  async function deleteMarker(id) {
    const r = await fetch('/api/markers/' + id, {method: 'DELETE'});
    if (r.ok) { state.markers = state.markers.filter(m => m.id !== id); renderMarkers(); }
  }
  async function editMarker(m) {
    const text = window.prompt('Edit note', m.note || m.label || '');
    if (text == null) return;
    const r = await fetch('/api/markers/' + m.id, {method: 'PATCH', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({label: text.slice(0, 120), note: text.length > 120 ? text : null})});
    if (r.ok) { Object.assign(m, await r.json()); renderMarkers(); }
  }
  function renderMarkers() {
    const host = $('spMarkers');
    if (!host) return;
    if (!state.markers.length) {
      host.innerHTML = '<span class="angles-label">No notes yet. Press N to note a moment, or set A–B then N to save a loop.</span>';
    } else {
      host.innerHTML = state.markers.map(m => `
        <span class="sp-marker" data-id="${m.id}" title="${esc(m.note || m.label || '')}${m.t_end_sec != null ? ' (loop, click to play)' : ''} · double-click to edit">
          <b>${fmt(m.t_sec)}${m.t_end_sec != null ? '–' + fmt(m.t_end_sec) : ''}</b>${esc(m.label || m.kind)}
          <span class="x" data-del="${m.id}" title="Delete">✕</span></span>`).join('');
      host.querySelectorAll('.sp-marker').forEach(el => {
        const m = state.markers.find(x => x.id === +el.dataset.id);
        el.addEventListener('click', e => {
          if (e.target.dataset.del) { deleteMarker(m.id); return; }
          if (m.t_end_sec != null) { state.a = m.t_sec; state.b = m.t_end_sec; state.loop = true; syncRangeUi(); }
          state.player.currentTime = m.t_sec;
        });
        el.addEventListener('dblclick', () => editMarker(m));
      });
    }
    drawTimeline();
  }

  // ── Musicality (beats, counts, sections) ─────────────────────────────────
  async function loadMusic() {
    const vid = state.videoId;
    state.music = null;
    $('spMusic').textContent = '';
    try {
      const r = await fetch('/api/videos/' + vid + '/musicality?compact=1');
      if (!r.ok || vid !== state.videoId) {
        if (r.status === 404 && vid === state.videoId && window.PasoAudio) {
          $('spMusic').innerHTML = '<button class="sp-btn" id="spAnalyseSong" title="Find the beat and 1–8 count of this video&rsquo;s music">Analyse song</button>';
          $('spAnalyseSong').onclick = analyseSong;
        }
        drawTimeline(); return;
      }
      const m = await r.json();
      if (m && m.beats && m.beats.length) {
        state.music = m;
        $('spMusic').innerHTML = `${Math.round(m.bpm)} BPM <span class="px-estimate">estimate</span>`;
      }
    } catch (e) { /* no analysis yet */ }
    drawTimeline();
    updateCount();
  }
  async function analyseSong() {
    const vid = state.videoId;
    const el = $('spMusic');
    try {
      await PasoAudio.analyseVideo(vid, null, msg => { if (vid === state.videoId) el.textContent = msg; });
      if (vid === state.videoId) { state.counts = true; $('spCounts').classList.add('on'); loadMusic(); }
    } catch (e) { if (vid === state.videoId) el.textContent = e.message; }
  }
  function beatIndexAt(t) {
    const beats = state.music.beats;
    let lo = 0, hi = beats.length - 1;
    if (t < beats[0] - 0.08) return -1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (beats[mid] <= t + 0.04) lo = mid; else hi = mid - 1; }
    return lo;
  }
  function sectionAt(t) {
    const s = (state.music && state.music.sections) || [];
    return s.find(x => t >= x.start && t < x.end) || null;
  }
  function updateCount() {
    const el = $('spCount');
    if (!el) return;
    if (!state.counts || !state.music) { el.classList.add('px-hidden'); return; }
    const t = state.player.currentTime;
    const i = beatIndexAt(t);
    if (i < 0) { el.classList.add('px-hidden'); return; }
    const c = state.music.counts[i];
    const sec = sectionAt(t);
    el.classList.remove('px-hidden');
    el.classList.toggle('accent', c === 4 || c === 8);
    el.innerHTML = c + (sec ? `<small>${esc(sec.label)}</small>` : '');
    if (state.click && !state.player.paused && i !== state.lastBeatIdx) playClick(c);
    state.lastBeatIdx = i;
  }
  function playClick(count) {
    const ctx = state.audioCtx;
    if (!ctx) return;
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = count === 1 ? 1500 : (count === 4 || count === 8) ? 1100 : 800;
    g.gain.setValueAtTime(0.25, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.05);
    o.connect(g); g.connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.06);
  }

  // ── Timeline ─────────────────────────────────────────────────────────────
  const SECTION_COLORS = {intro: '#6b7280', derecho: '#3b82f6', majao: '#8b5cf6', mambo: '#ff8800', break: '#e04040', outro: '#6b7280'};
  function drawTimeline() {
    const c = $('spTimeline');
    const p = state.player;
    if (!c || !p) return;
    const w = c.clientWidth || 600, h = c.clientHeight || 34;
    if (c.width !== w) c.width = w;
    if (c.height !== h) c.height = h;
    const ctx = c.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    const dur = p.duration;
    if (!dur || !isFinite(dur)) return;
    const X = t => (t / dur) * w;
    if (state.music) {
      (state.music.sections || []).forEach(s => {
        ctx.fillStyle = SECTION_COLORS[s.kind] || '#555';
        ctx.globalAlpha = 0.28;
        ctx.fillRect(X(s.start), 0, Math.max(1, X(s.end) - X(s.start)), 8);
      });
      ctx.globalAlpha = 1;
      const beats = state.music.beats, counts = state.music.counts;
      const dense = beats.length / w > 0.25;
      for (let i = 0; i < beats.length; i++) {
        const one = counts[i] === 1;
        if (dense && !one) continue;
        ctx.fillStyle = one ? 'rgba(255,136,0,0.9)' : 'rgba(255,255,255,0.22)';
        ctx.fillRect(X(beats[i]), one ? 8 : 14, 1, one ? 14 : 6);
      }
    }
    if (state.a != null) {
      const b = state.b != null ? state.b : state.a;
      ctx.fillStyle = state.loop ? 'rgba(255,136,0,0.25)' : 'rgba(255,255,255,0.12)';
      ctx.fillRect(X(state.a), 0, Math.max(2, X(b) - X(state.a)), h);
    }
    state.markers.forEach(m => {
      ctx.fillStyle = m.kind === 'mistake' ? '#e04040' : m.kind === 'highlight' ? '#00aa46' : '#6ab0f6';
      if (m.t_end_sec != null) { ctx.globalAlpha = 0.35; ctx.fillRect(X(m.t_sec), h - 9, X(m.t_end_sec) - X(m.t_sec), 5); ctx.globalAlpha = 1; }
      ctx.beginPath(); ctx.moveTo(X(m.t_sec) - 4, h); ctx.lineTo(X(m.t_sec) + 4, h); ctx.lineTo(X(m.t_sec), h - 8); ctx.fill();
    });
    ctx.fillStyle = '#fff';
    ctx.fillRect(X(p.currentTime) - 1, 0, 2, h);
  }
  function onTimelineClick(e) {
    const p = state.player, c = e.currentTarget;
    if (!p || !p.duration) return;
    const r = c.getBoundingClientRect();
    p.currentTime = Math.max(0, Math.min(p.duration, ((e.clientX - r.left) / r.width) * p.duration));
  }

  // ── Frame loop ───────────────────────────────────────────────────────────
  function tick() {
    const p = state.player;
    if (!p) return;
    if (state.loop && state.a != null && state.b != null && p.currentTime >= state.b) p.currentTime = state.a;
    $('spTime').textContent = fmt(p.currentTime) + '  f' + Math.round(p.currentTime * state.fps);
    $('spPlay').textContent = p.paused ? '▶︎' : '❚❚';
    updateCount();
    drawTimeline();
    state.rafId = requestAnimationFrame(tick);
  }
  function measureFps() {
    const p = state.player;
    if (!p || !p.requestVideoFrameCallback) return;
    let last = null;
    const cb = (now, meta) => {
      if (state.player !== p) return;
      if (last && meta.mediaTime > last.mediaTime && meta.presentedFrames - last.presentedFrames === 1) {
        const dt = meta.mediaTime - last.mediaTime;
        if (dt > 0.004 && dt < 0.2) state.fpsSamples.push(1 / dt);
      }
      last = meta;
      if (state.fpsSamples.length < 40) p.requestVideoFrameCallback(cb);
      else {
        const s = state.fpsSamples.slice().sort((x, y) => x - y);
        const med = s[s.length >> 1];
        const common = [23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 120, 240];
        state.fps = common.reduce((b, c) => Math.abs(c - med) < Math.abs(b - med) ? c : b, 30);
      }
    };
    p.requestVideoFrameCallback(cb);
  }

  // ── Keyboard ─────────────────────────────────────────────────────────────
  function onKey(e) {
    if (!state.player || !document.getElementById('videoModal').classList.contains('open')) return;
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.target.isContentEditable) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    const map = {
      ' ': togglePlay, 'ArrowLeft': () => e.shiftKey ? seekBy(-1) : step(-1), 'ArrowRight': () => e.shiftKey ? seekBy(1) : step(1),
      ',': () => step(-1), '.': () => step(1), '-': () => nudgeSpeed(-1), '=': () => nudgeSpeed(1), '+': () => nudgeSpeed(1),
      '[': setA, ']': setB, 'l': toggleLoop, 'L': toggleLoop, 'm': toggleMirror, 'M': toggleMirror,
      'c': toggleCounts, 'C': toggleCounts, 'k': toggleClick, 'K': toggleClick, 'n': startNote, 'N': startNote,
      't': startTag, 'T': startTag,
      '?': toggleHelp, 'Home': () => { state.player.currentTime = state.a != null ? state.a : 0; },
    };
    const fn = map[k];
    if (!fn) return;
    e.preventDefault();
    e.stopPropagation();
    fn();
  }
  function seekBy(s) { const p = state.player; p.currentTime = Math.max(0, Math.min(p.duration || 1e9, p.currentTime + s)); }

  function context() {
    const p = state.player;
    return {videoId: state.videoId, t: p ? p.currentTime : 0, player: p,
            range: state.a != null && state.b != null ? {a: state.a, b: state.b} : null, toast};
  }

  // ── Public API ───────────────────────────────────────────────────────────
  window.StudioPlayer = {
    attach(opts) {
      buildUi();
      this.detach(true);
      state.videoId = opts.videoId;
      state.player = $('videoPlayer');
      state.wrapper = state.player.parentElement;
      state.fps = opts.fps || 30;
      state.fpsSamples = [];
      state.player.playbackRate = 1;
      $('spSpeed').value = '1';
      state.markers = [];
      renderMarkers();
      loadMarkers();
      loadMusic();
      measureFps();
      if (!state.rafId) state.rafId = requestAnimationFrame(tick);
    },
    detach(keepUi) {
      if (state.rafId) cancelAnimationFrame(state.rafId);
      state.rafId = null;
      if (state.wrapper) state.wrapper.classList.remove('sp-mirror');
      Object.assign(state, {a: null, b: null, loop: false, mirror: false, click: false, music: null, lastBeatIdx: -1});
      ['spA', 'spB', 'spLoop', 'spMirror', 'spClick'].forEach(id => $(id) && $(id).classList.remove('on'));
      const help = $('spHelp'); if (help) help.remove();
      const cnt = $('spCount'); if (cnt) cnt.classList.add('px-hidden');
      if (!keepUi) { state.videoId = null; state.player = null; }
    },
    registerAction(a) { if (!actions.find(x => x.id === a.id)) actions.push(a); renderActions(); },
    seek(t) { if (state.player) state.player.currentTime = t; },
    setRange(a, b) { state.a = a; state.b = b; state.loop = b != null; syncRangeUi(); },
    addMarker,
    reloadMusic: loadMusic,
    context,
  };
  document.addEventListener('keydown', onKey, true);
})();
