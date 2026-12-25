// Movement-intelligence helpers for the Testing lab (port of core/static/js/movement.js, the
// panel shared with the Flask Studio). Pure functions over a paso.movement.v1 analysis.

export type Series = {
  values: (number | null)[]
  confidence?: (number | null)[]
  unit?: string
  kind?: string
  description?: string
}

export type MovementEvent = {
  type: string
  t: number
  t_end?: number
  dancer: number
  kind?: string
  confidence?: number
  reliable?: boolean
  data?: {
    foot?: 'left' | 'right'
    travelling?: boolean
    during_turn?: boolean
    rotation_deg?: number
    direction?: string
    reasons?: string[]
    reason?: string
  }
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
  torso_inclination_mean_deg?: Num
  isolation_range?: Record<string, Num>
  symmetry?: Record<string, Num>
  stability?: Record<string, Num>
  smoothness_ldlj?: Record<string, Num>
}

export type Dancer = {
  index: number
  track_id: number | string
  role?: 'lead' | 'follow' | null
  series?: Record<string, Series>
  summary?: DancerSummary
  quality?: {
    flags?: string[]
    reliability?: Record<string, string>
    mean_confidence?: Num
    missing_landmark_ratio?: number
    coverage?: number
  }
}

export type PairSummary = {
  activity_correlation?: Num
  activity_lag_sec?: Num
  step_timing_offset_ms_median?: Num
  distance_bu?: { median?: Num; min?: Num; max?: Num }
  matched_steps?: Num
}

export type Analysis = {
  dancers: Dancer[]
  pairs?: { series?: Record<string, Series>; summary: PairSummary }[]
  events: MovementEvent[]
  timeline: { t: number[] }
  quality?: { flags?: string[] }
  input?: { timestamps?: { duration_sec?: number } }
}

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

/** Colours as CSS custom properties, so the list and the canvases share them. */
export const COLORS = { lead: '--chart-2', follow: '--chart-1', idx: ['--chart-2', '--chart-1', '--chart-3', '--chart-4'], pair: '--chart-4' }

export function dancerColorVar(d: Dancer) {
  if (d.role === 'lead') return COLORS.lead
  if (d.role === 'follow') return COLORS.follow
  return COLORS.idx[d.index] ?? '--chart-3'
}

export const cssVar = (name: string) => `var(${name})`

export function dancerName(d: Dancer) {
  if (d.role) return d.role.charAt(0).toUpperCase() + d.role.slice(1)
  return `Dancer ${d.index + 1}`
}

/** m:ss.ss */
export function fmtTime(t: number) {
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(2)}`
}

/** Metric options available in this analysis, grouped. */
export function availableMetrics(data: Analysis) {
  const avail = new Set<string>()
  data.dancers.forEach((d) => Object.keys(d.series || {}).forEach((k) => avail.add(k)))
  const pair = data.pairs?.[0]
  if (pair?.series) Object.keys(pair.series).forEach((k) => avail.add(`pair.${k}`))
  return METRIC_GROUPS.map(([group, items]) => [group, items.filter(([k]) => avail.has(k))] as [string, [string, string][]]).filter(
    ([, items]) => items.length,
  )
}

export function seriesFor(data: Analysis, dancerIdx: number, key: string): Series | null {
  if (key.startsWith('pair.')) {
    const p = data.pairs?.[0]
    return p?.series?.[key.slice(5)] ?? null
  }
  return data.dancers[dancerIdx]?.series?.[key] ?? null
}

export type Plot = { idx: number; colorVar: string; name: string }

export function plottedDancers(data: Analysis, dancerSel: string, key: string): Plot[] {
  if (key.startsWith('pair.')) return [{ idx: 0, colorVar: COLORS.pair, name: 'Pair' }]
  const list = dancerSel === 'both' || dancerSel === '' ? data.dancers : [data.dancers[Number(dancerSel)]]
  return list.filter(Boolean).map((d) => ({ idx: d.index, colorVar: dancerColorVar(d), name: dancerName(d) }))
}

export function visibleEvents(data: Analysis, plots: Plot[], key: string) {
  return data.events.filter((e) => key.startsWith('pair.') || plots.some((p) => p.idx === e.dancer))
}

export function timelineIndex(data: Analysis, time: number) {
  const t = data.timeline.t
  let lo = 0
  let hi = t.length - 1
  while (lo < hi) {
    const m = (lo + hi) >> 1
    if (t[m] < time) lo = m + 1
    else hi = m
  }
  return lo
}

export function describeEvent(e: MovementEvent) {
  const d = e.data || {}
  const parts = [EVENT_LABEL[e.type] || e.type]
  if (d.foot) parts.push(d.foot === 'left' ? 'L' : 'R')
  if (e.type === 'step') {
    parts.push(d.travelling ? 'travel' : 'in place')
    if (d.during_turn) parts.push('in turn')
  }
  if (e.type === 'turn') parts.push(`${d.rotation_deg || ''}°${d.direction ? ` ${d.direction}` : ''}`)
  if ((e.type === 'pause' || e.type === 'turn') && e.t_end !== undefined) parts.push(`(${(e.t_end - e.t).toFixed(1)}s)`)
  if (e.type === 'segment_boundary') parts.push((d.reasons || [d.reason]).join(', ').replace(/_/g, ' '))
  return parts.join(' ')
}

/** Graph geometry shared by the movement graph and the truth strip (CSS pixels). */
export const GRAPH_PAD = { l: 44, r: 10, t: 10, b: 34 }
export const graphX = (width: number, maxTime: number) => (s: number) => GRAPH_PAD.l + (s / maxTime) * (width - GRAPH_PAD.l - GRAPH_PAD.r)

export const fmtNum = (v: Num | string, d = 2, suffix = '') =>
  v === null || v === undefined ? '--' : typeof v === 'number' ? `${+v.toFixed(d)}${suffix}` : `${v}${suffix}`

// ── Annotations (real clips) ─────────────────────────────────────────────────

export type AnnTurn = { t: number; t_end: number; direction: string; rotation_deg: number }
export type AnnDancer = { steps: number[]; taps: number[]; turns: AnnTurn[] }
export type Annotations = { dancers: AnnDancer[] }
export type TruthEvent = { type: string; t: number; t_end?: number; dancer: number }

export const hasAnnotations = (ann: Annotations) => ann.dancers.some((d) => d && (d.steps.length || d.taps.length || d.turns.length))

export function annotationsToTruth(ann: Annotations): TruthEvent[] {
  const out: TruthEvent[] = []
  ann.dancers.forEach((d, di) => {
    if (!d) return
    d.steps.forEach((t) => out.push({ type: 'step', t, dancer: di }))
    d.taps.forEach((t) => out.push({ type: 'tap', t, dancer: di }))
    d.turns.forEach((x) => out.push({ type: 'turn', t: x.t, t_end: x.t_end, dancer: di }))
  })
  return out
}
