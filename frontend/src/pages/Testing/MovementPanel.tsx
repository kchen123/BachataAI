// Movement panel for the Testing lab: metric graph with event strip and playhead (click to seek),
// the truth strip under it, the live readout, the event list and the per-dancer summary.
// Port of core/static/js/movement.js; colours come from tokens.css.
import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { cx } from '../../ui/cx'
import { resolveVar, sizeCanvas, useThemeTick } from './canvas'
import {
  cssVar,
  dancerColorVar,
  dancerName,
  describeEvent,
  fmtNum,
  fmtTime,
  GRAPH_PAD,
  graphX,
  seriesFor,
  timelineIndex,
  UNIT_LABEL,
  type Analysis,
  type MovementEvent,
  type Plot,
  type TruthEvent,
} from './movement'

const GRAPH_H = 150
const TRUTH_H = 16

type Marker = { x: number; t: number }

export function MovementGraph({
  data,
  plots,
  metric,
  events,
  maxTime,
  time,
  width,
  onSeek,
}: {
  data: Analysis
  plots: Plot[]
  metric: string
  events: MovementEvent[]
  maxTime: number
  time: number
  width: number
  onSeek: (t: number) => void
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const base = useRef<HTMLCanvasElement | null>(null)
  const markers = useRef<Marker[]>([])
  const theme = useThemeTick()
  const [title, setTitle] = useState('')
  const [drawn, setDrawn] = useState(0)
  const stripY = GRAPH_H - GRAPH_PAD.b + 9

  // The graph without the playhead
  useEffect(() => {
    const c = ref.current
    if (!c || width <= 0) return
    const g = base.current ?? document.createElement('canvas')
    base.current = g
    const ctx = sizeCanvas(g, width, GRAPH_H)
    const w = width
    const h = GRAPH_H
    const pad = GRAPH_PAD
    const t = data.timeline.t
    const X = graphX(w, maxTime)

    let lo = Infinity
    let hi = -Infinity
    let unit = ''
    let kind = ''
    let desc = ''
    plots.forEach((p) => {
      const s = seriesFor(data, p.idx, metric)
      if (!s) return
      unit = s.unit ?? ''
      kind = s.kind ?? ''
      desc = s.description ?? ''
      s.values.forEach((v) => {
        if (v !== null) {
          lo = Math.min(lo, v)
          hi = Math.max(hi, v)
        }
      })
    })
    if (unit === 'ratio') [lo, hi] = [0, 1]
    if (unit === 'cos' || unit === 'r') [lo, hi] = [-1, 1]
    if (!Number.isFinite(lo)) [lo, hi] = [0, 1]
    if (hi - lo < 1e-6) hi = lo + 1
    const span = hi - lo
    lo -= span * 0.05
    hi += span * 0.05
    const Y = (v: number) => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b)

    ctx.fillStyle = resolveVar(c, '--surface-sunken')
    ctx.fillRect(0, 0, w, h)
    ctx.strokeStyle = resolveVar(c, '--chart-grid')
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
        if (e.type === 'turn') {
          ctx.fillStyle = resolveVar(c, '--chart-4')
          ctx.globalAlpha = 0.12
        } else {
          ctx.fillStyle = resolveVar(c, '--chart-shade')
        }
        ctx.fillRect(X(e.t), pad.t, Math.max(2, X(e.t_end) - X(e.t)), h - pad.t - pad.b)
        ctx.globalAlpha = 1
      }
      if (e.type === 'segment_boundary') {
        ctx.strokeStyle = resolveVar(c, '--border-strong')
        ctx.setLineDash([3, 3])
        ctx.beginPath()
        ctx.moveTo(X(e.t), pad.t)
        ctx.lineTo(X(e.t), h - pad.b)
        ctx.stroke()
        ctx.setLineDash([])
      }
    })

    plots.forEach((p) => {
      const s = seriesFor(data, p.idx, metric)
      if (!s) return
      ctx.strokeStyle = resolveVar(c, p.colorVar)
      ctx.lineWidth = 1.5
      for (let i = 1; i < s.values.length; i++) {
        const a = s.values[i - 1]
        const b = s.values[i]
        if (a === null || b === null) continue
        const conf = s.confidence ? Math.min(s.confidence[i - 1] ?? 0, s.confidence[i] ?? 0) : 1
        ctx.globalAlpha = conf >= 0.5 ? 0.9 : 0.25
        ctx.beginPath()
        ctx.moveTo(X(t[i - 1]), Y(a))
        ctx.lineTo(X(t[i]), Y(b))
        ctx.stroke()
      }
      ctx.globalAlpha = 1
    })

    // event strip: ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn
    const ms: Marker[] = []
    events.forEach((e) => {
      if (!['step', 'tap', 'pivot', 'turn'].includes(e.type)) return
      const d = data.dancers[e.dancer]
      const x = X(e.t)
      ctx.fillStyle = d ? resolveVar(c, dancerColorVar(d)) : resolveVar(c, '--text')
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
      } else {
        ctx.font = '10px sans-serif'
        ctx.textAlign = 'center'
        ctx.fillText('↻', x, stripY + 4)
      }
      ctx.globalAlpha = 1
      ms.push({ x, t: e.t })
    })
    markers.current = ms

    const mono = resolveVar(c, '--mono', 'monospace')
    ctx.fillStyle = resolveVar(c, '--text-3')
    ctx.font = `9px ${mono}`
    ctx.textAlign = 'center'
    const step = maxTime > 120 ? 30 : maxTime > 60 ? 15 : maxTime > 30 ? 10 : 5
    for (let s = 0; s <= maxTime; s += step) ctx.fillText(`${s}s`, X(s), h - 4)
    ctx.textAlign = 'right'
    const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2))
    ctx.fillText(fmt(hi), pad.l - 4, pad.t + 8)
    ctx.fillText(fmt(lo), pad.l - 4, h - pad.b)
    ctx.textAlign = 'left'
    ctx.fillText((UNIT_LABEL[unit] ?? unit) + (kind === 'inferred' ? ' · est.' : ''), 4, pad.t + (h - pad.t - pad.b) / 2)
    setTitle(
      `${desc}${kind ? ` [${kind}]` : ''}` +
        '\nFaded line = low landmark confidence. ▲ left-foot step, ▼ right-foot step, • tap, ◆ pivot, ↻ turn. Shaded = turn/pause.' +
        '\nClick a marker to jump to that event, or anywhere else to seek.',
    )
    setDrawn((n) => n + 1)
  }, [data, plots, metric, events, maxTime, width, theme, stripY])

  // Playhead
  useEffect(() => {
    const c = ref.current
    const g = base.current
    if (!c || !g || width <= 0) return
    const ctx = sizeCanvas(c, width, GRAPH_H)
    ctx.drawImage(g, 0, 0, width, GRAPH_H)
    const x = graphX(width, maxTime)(time)
    ctx.strokeStyle = resolveVar(c, '--danger', 'red')
    ctx.lineWidth = 1.5
    ctx.beginPath()
    ctx.moveTo(x, GRAPH_PAD.t)
    ctx.lineTo(x, GRAPH_H - GRAPH_PAD.b)
    ctx.stroke()
  }, [time, drawn, width, maxTime])

  function onClick(ev: MouseEvent<HTMLCanvasElement>) {
    const rect = ev.currentTarget.getBoundingClientRect()
    const x = ev.clientX - rect.left
    const y = ev.clientY - rect.top
    if (Math.abs(y - stripY) <= 9) {
      let best: Marker | null = null
      for (const m of markers.current)
        if (Math.abs(m.x - x) <= 6 && (!best || Math.abs(m.x - x) < Math.abs(best.x - x))) best = m
      if (best) {
        onSeek(best.t)
        return
      }
    }
    const tt = ((x - GRAPH_PAD.l) / (width - GRAPH_PAD.l - GRAPH_PAD.r)) * maxTime
    if (tt >= 0 && tt <= maxTime) onSeek(tt)
  }

  return <canvas ref={ref} className="tst-graph" title={title} onClick={onClick} />
}

export function TruthStrip({
  data,
  truth,
  show,
  maxTime,
  width,
}: {
  data: Analysis | null
  truth: TruthEvent[]
  show: boolean
  maxTime: number
  width: number
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const theme = useThemeTick()
  useEffect(() => {
    const c = ref.current
    if (!c || width <= 0) return
    const ctx = sizeCanvas(c, width, TRUTH_H)
    ctx.clearRect(0, 0, width, TRUTH_H)
    if (!data || !show) return
    const X = graphX(width, maxTime)
    ctx.fillStyle = resolveVar(c, '--text-3')
    ctx.font = `9px ${resolveVar(c, '--mono', 'monospace')}`
    ctx.fillText('truth', 4, 11)
    truth.forEach((e) => {
      const d = data.dancers[e.dancer]
      ctx.fillStyle = d ? resolveVar(c, dancerColorVar(d)) : resolveVar(c, '--text')
      if ((e.type === 'turn' || e.type === 'pause') && e.t_end !== undefined) {
        ctx.globalAlpha = 0.35
        ctx.fillRect(X(e.t), 3, Math.max(2, X(e.t_end) - X(e.t)), 10)
        ctx.globalAlpha = 1
      } else if (e.type === 'step') {
        ctx.fillRect(X(e.t) - 1, 2, 2, 12)
      } else {
        ctx.beginPath()
        ctx.arc(X(e.t), 8, 2, 0, Math.PI * 2)
        ctx.fill()
      }
    })
  }, [data, truth, show, maxTime, width, theme])
  return <canvas ref={ref} className="tst-truth" title="Truth: ground-truth events (synthetic) or your annotations" />
}

export function Readout({ data, plots, metric, time }: { data: Analysis; plots: Plot[]; metric: string; time: number }) {
  if (!data.timeline.t.length) return null
  const i = timelineIndex(data, time)
  return (
    <span className="tst-readout">
      {plots.map((p) => {
        const s = seriesFor(data, p.idx, metric)
        if (!s) return null
        const v = s.values[i]
        const c = s.confidence ? s.confidence[i] : 1
        const val = v === null || v === undefined ? '--' : Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(2)
        return (
          <span key={p.idx} style={{ color: cssVar(p.colorVar) }}>
            {p.name}: {val}
            {c !== null && c !== undefined && c < 0.5 && v !== null ? ' (low conf.)' : ''}
          </span>
        )
      })}
    </span>
  )
}

export function EventList({
  data,
  events,
  filter,
  time,
  onSeek,
}: {
  data: Analysis
  events: MovementEvent[]
  filter: string
  time: number
  onSeek: (t: number) => void
}) {
  const shown = useMemo(
    () => events.filter((e) => (filter === 'all' ? e.type !== 'segment_boundary' : e.type === filter)),
    [events, filter],
  )
  let active = -1
  let bestD = 0.3
  shown.forEach((e, i) => {
    const d = Math.abs(e.t - time)
    if (d < bestD) {
      bestD = d
      active = i
    }
  })
  if (!shown.length) return <div className="tst-events__empty">No events of this type.</div>
  return (
    <div className="tst-events">
      {shown.map((e, i) => {
        const d = data.dancers[e.dancer]
        const col = d ? cssVar(dancerColorVar(d)) : undefined
        const unrel = e.reliable === false
        return (
          <button
            key={`${e.type}-${e.t}-${e.dancer}-${i}`}
            type="button"
            className={cx('tst-event', unrel && 'tst-event--low', i === active && 'is-active')}
            title={`${e.kind ?? ''}; confidence ${e.confidence ?? ''}${unrel ? ' (low — treat with caution)' : ''}`}
            onClick={() => onSeek(e.t)}
          >
            <span className="tst-label">{fmtTime(e.t)}</span>
            <span style={{ color: col }}>{d ? dancerName(d) : ''}</span>
            <span className="tst-value" style={{ color: col }}>
              {describeEvent(e)}
              {unrel ? ' ⚠' : ''}
            </span>
          </button>
        )
      })}
    </div>
  )
}

function Cells({ cells, colorVar }: { cells: [string, string][]; colorVar?: string }) {
  return (
    <div className="tst-cells">
      {cells.map(([label, val]) => (
        <div key={label} className="tst-cell">
          <span className="tst-label">{label}</span>
          <span className="tst-value" style={colorVar ? { color: cssVar(colorVar) } : undefined}>
            {val}
          </span>
        </div>
      ))}
    </div>
  )
}

export function MovementSummary({ data }: { data: Analysis }) {
  const n = fmtNum
  const p = data.pairs?.[0]
  return (
    <div className="tst-summary">
      {data.dancers.map((d) => {
        const s = d.summary || {}
        const q = d.quality || {}
        const iso = s.isolation_range || {}
        const sym = s.symmetry || {}
        const stab = s.stability || {}
        const flags = (q.flags || []).map((f) => f.replace(/_/g, ' '))
        const weak = Object.entries(q.reliability || {})
          .filter(([, v]) => v !== 'ok')
          .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`)
        const good = flags.length === 0
        const pivots = data.events.filter((e) => e.dancer === d.index && e.type === 'pivot').length
        const col = dancerColorVar(d)
        return (
          <div key={d.index} className="tst-person">
            <div className="tst-person__label" style={{ color: cssVar(col) }}>
              {dancerName(d)}{' '}
              <span className="tst-label" title={[...flags, ...weak].join('\n') || 'No data-quality issues detected'}>
                · data {good ? 'good' : 'limited'}
                {good ? '' : ` (${flags.length} issue${flags.length > 1 ? 's' : ''})`} — hover for details
              </span>
            </div>
            <Cells
              colorVar={col}
              cells={[
                ['Steps', n(s.steps, 0)],
                ['Taps', n(s.taps, 0)],
                ['Pivots', String(pivots)],
                ['Turns', n(s.turns, 0) + (s.turn_rotation_deg ? ` (${s.turn_rotation_deg}°)` : '')],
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
                ['Missing landmarks', q.missing_landmark_ratio !== undefined ? `${Math.round(q.missing_landmark_ratio * 100)}%` : '--'],
                ['Visible in clip', q.coverage !== undefined ? `${Math.round(q.coverage * 100)}%` : '--'],
              ]}
            />
          </div>
        )
      })}
      {p && (
        <div className="tst-person">
          <div className="tst-person__label">Lead / follow</div>
          <Cells
            cells={[
              ['Movement correlation', n(p.summary.activity_correlation)],
              [
                'Timing lag',
                p.summary.activity_lag_sec === null || p.summary.activity_lag_sec === undefined
                  ? '--'
                  : `${Math.round(p.summary.activity_lag_sec * 1000)} ms`,
              ],
              [
                'Step timing offset',
                p.summary.step_timing_offset_ms_median === null || p.summary.step_timing_offset_ms_median === undefined
                  ? '--'
                  : `${p.summary.step_timing_offset_ms_median} ms`,
              ],
              ['Distance (median)', n(p.summary.distance_bu?.median)],
              [
                'Distance range',
                p.summary.distance_bu && p.summary.distance_bu.min !== null && p.summary.distance_bu.min !== undefined
                  ? `${n(p.summary.distance_bu.min)}–${n(p.summary.distance_bu.max)}`
                  : '--',
              ],
              ['Matched steps', n(p.summary.matched_steps, 0)],
            ]}
          />
        </div>
      )}
      <div className="tst-note">
        Measured in the 2D video image; body units = torso length. Weight shift, support, facing, turns and pivots are estimates.
      </div>
    </div>
  )
}
