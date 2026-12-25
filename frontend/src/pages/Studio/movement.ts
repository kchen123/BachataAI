// Movement intelligence (M1, paso.movement.v1): types, labels and pure helpers, plus the canvas
// drawing for the metric graph and the overlays on the pose canvas. Port of core/static/js/movement.js.
// No React and no fetching here; MovementPanel.tsx owns state and the API calls.

export type MovementSeries = {
  values: (number | null)[]
  confidence?: (number | null)[] | null
  unit: string
  kind?: string
  description?: string
}

export type MovementEvent = {
  type: 'step' | 'tap' | 'pivot' | 'turn' | 'pause' | 'facing_change' | 'segment_boundary' | string
  t: number
  t_end?: number
  dancer: number
  kind?: string
  confidence?: number
  reliable?: boolean
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data?: Record<string, any>
}

type Num = number | null | undefined

export type DancerSummary = {
  steps?: Num
  taps?: Num
  turns?: Num
  turn_rotation_deg?: Num
  cadence_steps_per_min?: Num
  step_length_leg_median?: Num
  vertical_range_bu?: Num
  isolation_range?: Record<string, Num>
  symmetry?: Record<string, Num>
  stability?: Record<string, Num>
  torso_inclination_mean_deg?: Num
  smoothness_ldlj?: Record<string, Num>
  [k: string]: unknown
}

export type MovementDancer = {
  index: number
  role?: string | null
  track_id: number | string
  series?: Record<string, MovementSeries>
  summary?: DancerSummary
  quality?: {
    flags?: string[]
    reliability?: Record<string, string> | string
    mean_confidence?: Num
    missing_landmark_ratio?: number
    coverage?: number
  }
}

export type PairSummary = {
  activity_correlation?: Num
  activity_lag_sec?: Num
  step_timing_offset_ms_median?: Num
  distance_bu?: { median?: Num; min?: Num; max?: Num } | null
  matched_steps?: Num
}

export type MovementPair = { series?: Record<string, MovementSeries>; summary: PairSummary }

export type MovementData = {
  dancers: MovementDancer[]
  pairs?: MovementPair[]
  events: MovementEvent[]
  timeline: { t: number[] }
  quality?: { flags?: string[] }
  video_id?: number
}

export type MovementColours = { lead: string; follow: string; idx: string[] }

export type Overlays = { feet: boolean; hip: boolean; events: boolean }

export const METRIC_GROUPS: [string, [string, string][]][] = [
  ['Rhythm & steps', [['activity', 'Movement intensity'], ['centre.speed', 'Hip speed'], ['vertical.hip', 'Vertical bounce']]],
  ['Weight & support (estimates)', [['weight.left_proxy', 'Weight shift L/R'], ['support.left', 'Supporting leg']]],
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
]

export const UNIT_LABEL: Record<string, string> = { BU: 'body units', 'BU/s': 'body units/s', deg: '°', 'deg/s': '°/s', ratio: '', cos: '', r: 'r' }
export const EVENT_LABEL: Record<string, string> = {
  step: 'Step', tap: 'Tap', pivot: 'Pivot', turn: 'Turn', pause: 'Pause', facing_change: 'Facing change', segment_boundary: 'Segment',
}
export const EVENT_FILTERS: { key: string; label: string }[] = [
  { key: 'all', label: 'All' }, { key: 'step', label: 'Steps' }, { key: 'tap', label: 'Taps' }, { key: 'pivot', label: 'Pivots' },
  { key: 'turn', label: 'Turns' }, { key: 'pause', label: 'Pauses' }, { key: 'segment_boundary', label: 'Segments' },
]

export function fmtTime(t: number) {
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2)
}

export function dancerColour(d: MovementDancer, c: MovementColours) {
  if (d.role === 'lead') return c.lead
  if (d.role === 'follow') return c.follow
  return c.idx[d.index] || '#cc66ff'
}

export function dancerName(d: MovementDancer) {
  if (d.role) return d.role.charAt(0).toUpperCase() + d.role.slice(1)
  return 'Dancer ' + (d.index + 1)
}

/** Data-quality notes for the status line (the heel/toe note is expected and hidden). */
export function statusNote(data: MovementData) {
  const flags = (data.quality?.flags || []).filter((f) => f !== 'no_foot_landmarks_heel_toe')
  return flags.length ? 'Data notes: ' + flags.map((f) => f.replace(/_/g, ' ')).join('; ') : ''
}

/** Dancer options: "Both" when there are several, then each dancer by index. */
export function dancerOptions(data: MovementData) {
  const out: { value: string; label: string }[] = []
  if (data.dancers.length > 1) out.push({ value: 'both', label: 'Both' })
  data.dancers.forEach((d) => out.push({ value: String(d.index), label: dancerName(d) }))
  return out
}

/** Metric groups limited to the series this analysis has. */
export function metricOptions(data: MovementData) {
  const avail = new Set<string>()
  data.dancers.forEach((d) => Object.keys(d.series || {}).forEach((k) => avail.add(k)))
  const pair = data.pairs?.[0]
  if (pair?.series) Object.keys(pair.series).forEach((k) => avail.add('pair.' + k))
  return METRIC_GROUPS.map(([group, items]) => ({ group, items: items.filter(([k]) => avail.has(k)) })).filter((g) => g.items.length)
}

export function seriesFor(data: MovementData, dancerIdx: number, key: string): MovementSeries | null {
  if (key.startsWith('pair.')) {
    const p = data.pairs?.[0]
    return p?.series ? (p.series[key.slice(5)] ?? null) : null
  }
  const d = data.dancers[dancerIdx]
  return d?.series ? (d.series[key] ?? null) : null
}

export type Plot = { idx: number; colour: string; name: string }

export function plottedDancers(data: MovementData, dancerSel: string, key: string, colours: MovementColours, pairColour: string): Plot[] {
  if (key.startsWith('pair.')) return [{ idx: 0, colour: pairColour, name: 'Pair' }]
  const list = dancerSel === 'both' || dancerSel === '' ? data.dancers : [data.dancers[+dancerSel]]
  return list.filter(Boolean).map((d) => ({ idx: d.index, colour: dancerColour(d, colours), name: dancerName(d) }))
}

export function visibleEvents(data: MovementData, plots: Plot[], key: string) {
  return data.events.filter((e) => key.startsWith('pair.') || plots.some((p) => p.idx === e.dancer))
}

export function filterEvents(events: MovementEvent[], filter: string) {
  return events.filter((e) => (filter === 'all' ? e.type !== 'segment_boundary' : e.type === filter))
}

export function describeEvent(e: MovementEvent) {
  const d = e.data || {}
  const parts: string[] = [EVENT_LABEL[e.type] || e.type]
  if (d.foot) parts.push(d.foot === 'left' ? 'L' : 'R')
  if (e.type === 'step') {
    parts.push(d.travelling ? 'travel' : 'in place')
    if (d.during_turn) parts.push('in turn')
  }
  if (e.type === 'turn') parts.push((d.rotation_deg || '') + '°' + (d.direction ? ' ' + d.direction : ''))
  if ((e.type === 'pause' || e.type === 'turn') && e.t_end !== undefined) parts.push('(' + (e.t_end - e.t).toFixed(1) + 's)')
  if (e.type === 'segment_boundary') parts.push(((d.reasons as string[] | undefined) || [d.reason]).join(', ').replace(/_/g, ' '))
  return parts.join(' ')
}

/** Index of the first timeline sample at or after `time`. */
export function timelineIndex(t: number[], time: number) {
  let lo = 0
  let hi = t.length - 1
  while (lo < hi) {
    const m = (lo + hi) >> 1
    if (t[m] < time) lo = m + 1
    else hi = m
  }
  return lo
}

export type Readout = { name: string; colour: string; text: string }

export function readout(data: MovementData, plots: Plot[], key: string, time: number): Readout[] {
  if (!data.timeline.t.length) return []
  const i = timelineIndex(data.timeline.t, time)
  const out: Readout[] = []
  for (const p of plots) {
    const s = seriesFor(data, p.idx, key)
    if (!s) continue
    const v = s.values[i] ?? null
    const c = s.confidence ? (s.confidence[i] ?? null) : 1
    const val = v === null ? '--' : Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(2)
    out.push({ name: p.name, colour: p.colour, text: `${val}${c !== null && c < 0.5 && v !== null ? ' (low conf.)' : ''}` })
  }
  return out
}

/** The event closest to `time` within 0.3 s (highlighted in the list). */
export function currentEvent(events: MovementEvent[], time: number) {
  let best: MovementEvent | null = null
  let bestD = 0.3
  for (const e of events) {
    const d = Math.abs(e.t - time)
    if (d < bestD) {
      bestD = d
      best = e
    }
  }
  return best
}

const n = (v: unknown, digits = 2, suffix = '') =>
  v === null || v === undefined ? '--' : typeof v === 'number' ? +v.toFixed(digits) + suffix : String(v) + suffix

export type SummaryBlock = { label: string; colour: string | null; note?: string; title?: string; cells: [string, string][] }

/** Per-dancer and lead/follow summary cells, as the Flask Movement tab lists them. */
export function summaryBlocks(data: MovementData, colours: MovementColours): SummaryBlock[] {
  const blocks: SummaryBlock[] = data.dancers.map((d) => {
    const s = d.summary || {}
    const q = d.quality || {}
    const iso = s.isolation_range || {}
    const sym = s.symmetry || {}
    const stab = s.stability || {}
    const flags = (q.flags || []).map((f) => f.replace(/_/g, ' '))
    const rel = typeof q.reliability === 'object' && q.reliability ? q.reliability : {}
    const weak = Object.entries(rel)
      .filter(([, v]) => v !== 'ok')
      .map(([k, v]) => k.replace(/_/g, ' ') + ': ' + v)
    const good = flags.length === 0
    const pivots = data.events.filter((e) => e.dancer === d.index && e.type === 'pivot').length
    return {
      label: dancerName(d),
      colour: dancerColour(d, colours),
      note: `· data ${good ? 'good' : 'limited'}${good ? '' : ' (' + flags.length + ' issue' + (flags.length > 1 ? 's' : '') + ')'} — hover for details`,
      title: [...flags, ...weak].join('\n') || 'No data-quality issues detected',
      cells: [
        ['Steps', n(s.steps, 0)],
        ['Taps', n(s.taps, 0)],
        ['Pivots', String(pivots)],
        ['Turns', n(s.turns, 0) + (s.turn_rotation_deg ? ' (' + s.turn_rotation_deg + '°)' : '')],
        ['Steps/min', n(s.cadence_steps_per_min, 0)],
        ['Step length ×leg (est.)', n(s.step_length_leg_median)],
        ['Bounce range', n(s.vertical_range_bu)],
        ['Hip sway', n(iso.hip_x_bu)],
        ['Hip tilt', n(iso.hip_tilt_deg, 1, '°')],
        ['Shoulder isolation', n(iso.shoulder_tilt_deg, 1, '°')],
        ['Chest isolation', n(iso.chest_x_bu)],
        ['Head isolation', n(iso.head_x_bu)],
        ['Torso lean', n(s.torso_inclination_mean_deg, 1, '°')],
        ['Lean variation (est.)', n(stab.torso_inclination_sd_deg, 1, '°')],
        ['L/R symmetry (feet)', n(sym.ankle_path)],
        ['L/R symmetry (arms)', n(sym.wrist_path)],
        ['Smoothness (hips)', n((s.smoothness_ldlj || {}).hip_centre, 1)],
        ['Landmark confidence', n(q.mean_confidence)],
        ['Missing landmarks', q.missing_landmark_ratio !== undefined ? Math.round(q.missing_landmark_ratio * 100) + '%' : '--'],
        ['Visible in clip', q.coverage !== undefined ? Math.round(q.coverage * 100) + '%' : '--'],
      ],
    }
  })
  const p = data.pairs?.[0]
  if (p) {
    const s = p.summary || {}
    const dist = s.distance_bu
    blocks.push({
      label: 'Lead / follow',
      colour: null,
      cells: [
        ['Movement correlation', n(s.activity_correlation)],
        ['Timing lag', s.activity_lag_sec === null || s.activity_lag_sec === undefined ? '--' : Math.round(s.activity_lag_sec * 1000) + ' ms'],
        ['Step timing offset', s.step_timing_offset_ms_median === null || s.step_timing_offset_ms_median === undefined ? '--' : s.step_timing_offset_ms_median + ' ms'],
        ['Distance (median)', n(dist?.median)],
        ['Distance range', dist && dist.min !== null && dist.min !== undefined ? n(dist.min) + '–' + n(dist.max) : '--'],
        ['Matched steps', n(s.matched_steps, 0)],
      ],
    })
  }
  return blocks
}

// ── Graph ────────────────────────────────────────────────────────────────────

export type GraphTheme = { bg: string; grid: string; text: string; mono: string; turn: string; pause: string; segment: string; eventFallback: string }

export type GraphGeom = {
  pad: { l: number; r: number; t: number; b: number }
  maxTime: number
  width: number
  height: number
  stripY: number
  markers: { x: number; t: number }[]
  title: string
}

export const GRAPH_HEIGHT = 150

/** Draw the metric graph (lines, shaded turns/pauses, segment lines, event strip, axes) into ctx (CSS pixels). */
export function drawGraph(
  ctx: CanvasRenderingContext2D,
  opts: {
    data: MovementData
    width: number
    height: number
    duration: number
    key: string
    plots: Plot[]
    events: MovementEvent[]
    colours: MovementColours
    theme: GraphTheme
  },
): GraphGeom {
  const { data, width: w, height: h, key, plots, events, colours, theme } = opts
  const pad = { l: 44, r: 10, t: 10, b: 34 }
  const t = data.timeline.t
  const maxTime = opts.duration || (t.length ? t[t.length - 1] : 60) || 60
  const X = (s: number) => pad.l + (s / maxTime) * (w - pad.l - pad.r)

  let lo = Infinity
  let hi = -Infinity
  let unit = ''
  let kind = ''
  let desc = ''
  plots.forEach((p) => {
    const s = seriesFor(data, p.idx, key)
    if (!s) return
    unit = s.unit
    kind = s.kind ?? ''
    desc = s.description ?? ''
    s.values.forEach((v) => {
      if (v !== null) {
        lo = Math.min(lo, v)
        hi = Math.max(hi, v)
      }
    })
  })
  if (unit === 'ratio') {
    lo = 0
    hi = 1
  }
  if (unit === 'cos' || unit === 'r') {
    lo = -1
    hi = 1
  }
  if (!isFinite(lo)) {
    lo = 0
    hi = 1
  }
  if (hi - lo < 1e-6) hi = lo + 1
  const span = hi - lo
  lo -= span * 0.05
  hi += span * 0.05
  const Y = (v: number) => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b)

  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = theme.bg
  ctx.fillRect(0, 0, w, h)
  ctx.strokeStyle = theme.grid
  ctx.lineWidth = 0.5
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + ((h - pad.t - pad.b) * i) / 4
    ctx.beginPath()
    ctx.moveTo(pad.l, y)
    ctx.lineTo(w - pad.r, y)
    ctx.stroke()
  }

  events.forEach((e) => {
    if ((e.type === 'turn' || e.type === 'pause') && e.t_end !== undefined) {
      ctx.fillStyle = e.type === 'turn' ? theme.turn : theme.pause
      ctx.globalAlpha = e.type === 'turn' ? 0.14 : 0.08
      ctx.fillRect(X(e.t), pad.t, Math.max(2, X(e.t_end) - X(e.t)), h - pad.t - pad.b)
      ctx.globalAlpha = 1
    }
    if (e.type === 'segment_boundary') {
      ctx.strokeStyle = theme.segment
      ctx.globalAlpha = 0.5
      ctx.setLineDash([3, 3])
      ctx.beginPath()
      ctx.moveTo(X(e.t), pad.t)
      ctx.lineTo(X(e.t), h - pad.b)
      ctx.stroke()
      ctx.setLineDash([])
      ctx.globalAlpha = 1
    }
  })

  plots.forEach((p) => {
    const s = seriesFor(data, p.idx, key)
    if (!s) return
    ctx.strokeStyle = p.colour
    ctx.lineWidth = 1.5
    for (let i = 1; i < s.values.length; i++) {
      const a = s.values[i - 1]
      const b = s.values[i]
      if (a === null || b === null || a === undefined || b === undefined) continue
      const c = s.confidence ? Math.min(s.confidence[i - 1] ?? 0, s.confidence[i] ?? 0) : 1
      ctx.globalAlpha = c >= 0.5 ? 0.9 : 0.25
      ctx.beginPath()
      ctx.moveTo(X(t[i - 1]), Y(a))
      ctx.lineTo(X(t[i]), Y(b))
      ctx.stroke()
    }
    ctx.globalAlpha = 1
  })

  // Event strip: ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn
  const stripY = h - pad.b + 9
  const markers: { x: number; t: number }[] = []
  events.forEach((e) => {
    if (!['step', 'tap', 'pivot', 'turn'].includes(e.type)) return
    const d = data.dancers[e.dancer]
    const x = X(e.t)
    ctx.fillStyle = d ? dancerColour(d, colours) : theme.eventFallback
    ctx.globalAlpha = e.reliable === false ? 0.3 : 0.9
    if (e.type === 'step') {
      const up = e.data?.foot === 'left'
      ctx.beginPath()
      ctx.moveTo(x, stripY + (up ? -4 : 4))
      ctx.lineTo(x - 3, stripY)
      ctx.lineTo(x + 3, stripY)
      ctx.closePath()
      ctx.fill()
    } else if (e.type === 'tap') {
      ctx.beginPath()
      ctx.arc(x, stripY, 1.8, 0, Math.PI * 2)
      ctx.fill()
    } else if (e.type === 'pivot') {
      ctx.beginPath()
      ctx.moveTo(x, stripY - 3)
      ctx.lineTo(x + 3, stripY)
      ctx.lineTo(x, stripY + 3)
      ctx.lineTo(x - 3, stripY)
      ctx.closePath()
      ctx.fill()
    } else if (e.type === 'turn') {
      ctx.font = '10px sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText('↻', x, stripY + 4)
    }
    ctx.globalAlpha = 1
    markers.push({ x, t: e.t })
  })

  ctx.fillStyle = theme.text
  ctx.font = `10px ${theme.mono}`
  ctx.textAlign = 'center'
  const step = maxTime > 120 ? 30 : maxTime > 60 ? 15 : maxTime > 30 ? 10 : 5
  for (let s = 0; s <= maxTime; s += step) ctx.fillText(s + 's', X(s), h - 4)
  ctx.textAlign = 'right'
  const f = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2))
  ctx.fillText(f(hi), pad.l - 4, pad.t + 8)
  ctx.fillText(f(lo), pad.l - 4, h - pad.b)
  ctx.textAlign = 'left'
  ctx.fillText((UNIT_LABEL[unit] ?? unit) + (kind === 'inferred' ? ' · est.' : ''), 4, pad.t + (h - pad.t - pad.b) / 2)

  const title =
    desc +
    (kind ? ' [' + kind + ']' : '') +
    '\nFaded line = low landmark confidence. ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn. Shaded = turn/pause.' +
    '\nClick a marker to jump to that event, or anywhere else to seek.'
  return { pad, maxTime, width: w, height: h, stripY, markers, title }
}

/** Where a click on the graph should seek to: an event marker on the strip, else the time under the pointer. */
export function graphClickTime(geom: GraphGeom, x: number, y: number): number | null {
  if (Math.abs(y - geom.stripY) <= 9) {
    let best: { x: number; t: number } | null = null
    for (const m of geom.markers) if (Math.abs(m.x - x) <= 6 && (!best || Math.abs(m.x - x) < Math.abs(best.x - x))) best = m
    if (best) return best.t
  }
  const { pad, width, maxTime } = geom
  const tt = ((x - pad.l) / (width - pad.l - pad.r)) * maxTime
  return tt >= 0 && tt <= maxTime ? tt : null
}

// ── Overlays on the pose canvas ──────────────────────────────────────────────

/** (track id, keypoint index, time) → canvas position, or null when not visible. */
export type Projector = (trackId: number | string, kp: number, t: number) => [number, number] | null

export function drawOverlays(
  ctx: CanvasRenderingContext2D,
  data: MovementData,
  overlays: Overlays,
  project: Projector,
  time: number,
  colours: MovementColours,
  hipColour = '#ffffff',
) {
  const dancers = data.dancers
  const trail = (trackId: number | string, kps: number[], colour: string, width: number) => {
    const pts: ([number, number, number] | null)[] = []
    for (let k = 0; k <= 45; k++) {
      const t = time - k / 30
      if (t < 0) break
      const ps = kps.map((i) => project(trackId, i, t)).filter((p): p is [number, number] => !!p)
      if (ps.length === kps.length)
        pts.push([ps.reduce((a, p) => a + p[0], 0) / ps.length, ps.reduce((a, p) => a + p[1], 0) / ps.length, k / 45])
      else pts.push(null)
    }
    ctx.strokeStyle = colour
    ctx.lineWidth = width
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1]
      const b = pts[i]
      if (!a || !b) continue
      ctx.globalAlpha = Math.max(0.05, 1 - b[2]) * 0.85
      ctx.beginPath()
      ctx.moveTo(a[0], a[1])
      ctx.lineTo(b[0], b[1])
      ctx.stroke()
    }
    ctx.globalAlpha = 1
  }
  dancers.forEach((d) => {
    const col = dancerColour(d, colours)
    if (overlays.feet) {
      trail(d.track_id, [15], col, 2.5)
      trail(d.track_id, [16], col, 2.5)
    }
    if (overlays.hip) trail(d.track_id, [11, 12], hipColour, 2)
  })
  if (overlays.events) {
    data.events.forEach((e) => {
      if (!['step', 'tap', 'pivot', 'turn', 'pause'].includes(e.type)) return
      const end = e.t_end !== undefined ? e.t_end : e.t
      const age = time < e.t ? e.t - time : time > end ? time - end : 0
      if (age > 0.35) return
      const d = dancers[e.dancer]
      if (!d) return
      const kp = e.data?.foot ? (e.data.foot === 'left' ? 15 : 16) : 0
      const p = project(d.track_id, kp, Math.min(Math.max(time, e.t), end))
      if (!p) return
      const label = describeEvent(e) + (e.reliable === false ? ' ?' : '')
      ctx.globalAlpha = (1 - age / 0.35) * (e.reliable === false ? 0.5 : 1)
      ctx.font = 'bold 12px sans-serif'
      ctx.textAlign = 'center'
      const y = kp === 0 ? p[1] - 22 : p[1] + 22
      const tw = ctx.measureText(label).width + 10
      ctx.fillStyle = 'rgba(0,0,0,0.6)'
      ctx.fillRect(p[0] - tw / 2, y - 12, tw, 17)
      ctx.fillStyle = dancerColour(d, colours)
      ctx.fillText(label, p[0], y)
      ctx.globalAlpha = 1
    })
  }
}
