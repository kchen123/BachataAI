// Movement tab of the metrics panel (M1 movement intelligence): per-dancer metric graph with the
// event strip, a live readout, the event list, and the per-dancer / partner summary with data-quality
// notes. Port of core/static/js/movement.js and the Movement tab of videos.html.
import { Download } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Button } from '../../ui'
import {
  currentEvent, dancerColour, dancerName, dancerOptions, describeEvent, drawGraph, EVENT_FILTERS, filterEvents, fmtTime, graphClickTime,
  GRAPH_HEIGHT, metricOptions, plottedDancers, readout, summaryBlocks, timelineIndex, visibleEvents, type GraphGeom,
  type MovementColours, type MovementData,
} from './movement'
import type { MovementState } from './useMovement'

const token = (el: Element, name: string, fallback: string) => getComputedStyle(el).getPropertyValue(name).trim() || fallback

export function MovementTab({
  movement,
  videoRef,
  colours,
}: {
  movement: MovementState
  videoRef: RefObject<HTMLVideoElement | null>
  colours: MovementColours
}) {
  const { data, status, load, overlays, setOverlay, exportAnalysis } = movement
  useEffect(() => {
    load()
  }, [load])

  const dancers = useMemo(() => (data ? dancerOptions(data) : []), [data])
  const metrics = useMemo(() => (data ? metricOptions(data) : []), [data])
  const [dancerSel, setDancerSel] = useState('')
  const [metricSel, setMetricSel] = useState('activity')
  const [eventFilter, setEventFilter] = useState('all')
  const dancer = dancers.some((o) => o.value === dancerSel) ? dancerSel : (dancers[0]?.value ?? '')
  const allKeys = metrics.flatMap((g) => g.items.map(([k]) => k))
  const metric = allKeys.includes(metricSel) ? metricSel : allKeys.includes('activity') ? 'activity' : (allKeys[0] ?? '')

  const pairColour = useMemo(() => (typeof document !== 'undefined' ? token(document.documentElement, '--chart-4', '#ff8800') : '#ff8800'), [])
  const plots = useMemo(() => (data ? plottedDancers(data, dancer, metric, colours, pairColour) : []), [data, dancer, metric, colours, pairColour])
  const events = useMemo(() => (data ? visibleEvents(data, plots, metric) : []), [data, plots, metric])
  const listed = useMemo(() => filterEvents(events, eventFilter), [events, eventFilter])

  const seek = useCallback(
    (t: number) => {
      const v = videoRef.current
      if (v) v.currentTime = Math.max(0, t)
    },
    [videoRef],
  )

  // Follow the video: re-render when the timeline sample or the nearest event changes
  const [time, setTime] = useState(0)
  useEffect(() => {
    if (!data) return
    let raf = 0
    let key = ''
    const loop = () => {
      const t = videoRef.current?.currentTime ?? 0
      const ev = currentEvent(listed, t)
      const next = `${timelineIndex(data.timeline.t, t)}|${ev ? listed.indexOf(ev) : -1}`
      if (next !== key) {
        key = next
        setTime(t)
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [data, listed, videoRef])

  const active = currentEvent(listed, time)
  const reading = data ? readout(data, plots, metric, time) : []
  const blocks = useMemo(() => (data ? summaryBlocks(data, colours) : []), [data, colours])

  return (
    <div className="studio-movement">
      <div className="studio-movement__controls">
        {data && (
          <>
            <select className="input studio-player__select" value={dancer} onChange={(e) => setDancerSel(e.target.value)} aria-label="Dancer" title="Dancer">
              {dancers.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <select className="input studio-player__select" value={metric} onChange={(e) => setMetricSel(e.target.value)} aria-label="Metric" title="Metric">
              {metrics.map((g) => (
                <optgroup key={g.group} label={g.group}>
                  {g.items.map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </>
        )}
        <label className="studio-check" title="Recent foot paths on the video">
          <input type="checkbox" checked={overlays.feet} onChange={(e) => setOverlay('feet', e.target.checked)} />
          Feet trail
        </label>
        <label className="studio-check" title="Recent hip-centre path on the video">
          <input type="checkbox" checked={overlays.hip} onChange={(e) => setOverlay('hip', e.target.checked)} />
          Hip path
        </label>
        <label className="studio-check" title="Show steps, taps, pivots, turns and pauses on the video as they happen">
          <input type="checkbox" checked={overlays.events} onChange={(e) => setOverlay('events', e.target.checked)} />
          Event labels
        </label>
        <span className="studio-movement__readout">
          {reading.map((r) => (
            <span key={r.name} style={{ color: r.colour }}>
              {r.name}: {r.text}
            </span>
          ))}
        </span>
        <span className="studio-movement__spacer" />
        <Button size="sm" variant="ghost" icon={<Download />} onClick={() => exportAnalysis(false)} title="Download the full structured analysis (JSON)">
          Export
        </Button>
        <Button size="sm" variant="ghost" icon={<Download />} onClick={() => exportAnalysis(true)} title="Download the compact context used for AI coaching">
          Export AI
        </Button>
      </div>
      {status && <div className="studio-movement__status">{status}</div>}
      {data && (
        <>
          <MovementGraph data={data} metric={metric} plots={plots} events={events} colours={colours} videoRef={videoRef} onSeek={seek} />
          <div className="studio-movement__controls">
            <span className="studio-movement__label">Events</span>
            <select className="input studio-player__select" value={eventFilter} onChange={(e) => setEventFilter(e.target.value)} aria-label="Event type" title="Event type">
              {EVENT_FILTERS.map((f) => (
                <option key={f.key} value={f.key}>
                  {f.label}
                </option>
              ))}
            </select>
            <span className="studio-movement__label">click an event to jump to it</span>
          </div>
          <div className="studio-movement__events">
            {listed.length === 0 ? (
              <div className="studio-movement__label">No events of this type.</div>
            ) : (
              listed.map((e, i) => {
                const d = data.dancers[e.dancer]
                const col = d ? dancerColour(d, colours) : undefined
                const unrel = e.reliable === false
                return (
                  <button
                    key={`${e.type}-${e.t}-${e.dancer}-${i}`}
                    type="button"
                    className={`studio-angles__cell studio-movement__event${unrel ? ' is-low' : ''}${e === active ? ' is-active' : ''}`}
                    title={`${e.kind ?? ''}; confidence ${e.confidence ?? '--'}${unrel ? ' (low — treat with caution)' : ''}`}
                    onClick={() => seek(e.t)}
                  >
                    <span className="studio-angles__name">{fmtTime(e.t)}</span>
                    <span style={{ color: col }}>{d ? dancerName(d) : ''}</span>
                    <span className="studio-angles__value" style={{ color: col }}>
                      {describeEvent(e)}
                      {unrel ? ' ⚠' : ''}
                    </span>
                  </button>
                )
              })
            )}
          </div>
          <div className="studio-angles">
            {blocks.map((b) => (
              <div key={b.label} className="studio-angles__person">
                <div className="studio-angles__label">
                  {b.colour && <span className="studio-legend__swatch" style={{ background: b.colour }} />}
                  <span style={b.colour ? { color: b.colour } : undefined}>{b.label}</span>
                  {b.note && (
                    <span className="studio-movement__label" title={b.title}>
                      {b.note}
                    </span>
                  )}
                </div>
                <div className="studio-angles__grid">
                  {b.cells.map(([label, val]) => (
                    <div key={label} className="studio-angles__cell">
                      <span className="studio-angles__name">{label}</span>
                      <span className="studio-angles__value">{val}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="studio-movement__foot">
            Measured in the 2D video image; body units = torso length. Weight shift, support, facing, turns and pivots are estimates.
          </div>
        </>
      )}
    </div>
  )
}

function MovementGraph({
  data,
  metric,
  plots,
  events,
  colours,
  videoRef,
  onSeek,
}: {
  data: MovementData
  metric: string
  plots: ReturnType<typeof plottedDancers>
  events: ReturnType<typeof visibleEvents>
  colours: MovementColours
  videoRef: RefObject<HTMLVideoElement | null>
  onSeek: (t: number) => void
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const geomRef = useRef<GraphGeom | null>(null)
  const [title, setTitle] = useState('')

  useEffect(() => {
    const canvas = canvasRef.current
    const video = videoRef.current
    if (!canvas || !video) return
    const graph = document.createElement('canvas') // the graph without the playhead
    let dpr = 1
    let lastTime = -1
    let raf = 0

    const drawAll = () => {
      const parent = canvas.parentElement
      const width = Math.max(200, parent ? parent.clientWidth : 0)
      const height = GRAPH_HEIGHT
      dpr = window.devicePixelRatio || 1
      for (const c of [canvas, graph]) {
        c.width = Math.round(width * dpr)
        c.height = Math.round(height * dpr)
      }
      canvas.style.width = `${width}px`
      canvas.style.height = `${height}px`
      const ctx = graph.getContext('2d')!
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const dur = video.duration
      const geom = drawGraph(ctx, {
        data,
        width,
        height,
        duration: dur && isFinite(dur) ? dur : 0,
        key: metric,
        plots,
        events,
        colours,
        theme: {
          bg: token(canvas, '--surface-sunken', 'transparent'),
          grid: token(canvas, '--chart-grid', 'rgba(128,128,128,0.3)'),
          text: token(canvas, '--text-3', 'gray'),
          mono: token(canvas, '--mono', 'monospace'),
          turn: token(canvas, '--chart-4', '#ff8800'),
          pause: token(canvas, '--text-3', 'gray'),
          segment: token(canvas, '--text-3', 'gray'),
          eventFallback: token(canvas, '--text', '#fff'),
        },
      })
      geomRef.current = geom
      setTitle(geom.title)
      lastTime = -1
    }

    const drawPlayhead = () => {
      const geom = geomRef.current
      const time = video.currentTime
      if (!geom || time === lastTime) return
      lastTime = time
      const ctx = canvas.getContext('2d')!
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      ctx.drawImage(graph, 0, 0)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const { pad, maxTime, width, height } = geom
      const x = pad.l + (time / maxTime) * (width - pad.l - pad.r)
      ctx.strokeStyle = token(canvas, '--danger', 'red')
      ctx.lineWidth = 1.5
      ctx.beginPath()
      ctx.moveTo(x, pad.t)
      ctx.lineTo(x, height - pad.b)
      ctx.stroke()
    }

    const loop = () => {
      drawPlayhead()
      raf = requestAnimationFrame(loop)
    }
    const redraw = () => {
      drawAll()
      drawPlayhead()
    }
    redraw()
    raf = requestAnimationFrame(loop)
    const ro = new ResizeObserver(redraw)
    if (canvas.parentElement) ro.observe(canvas.parentElement)
    const themeObs = new MutationObserver(redraw)
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    video.addEventListener('durationchange', redraw)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      themeObs.disconnect()
      video.removeEventListener('durationchange', redraw)
    }
  }, [data, metric, plots, events, colours, videoRef])

  return (
    <div className="studio-movement__graph">
      <canvas
        ref={canvasRef}
        className="studio-speed__canvas"
        title={title}
        aria-label="Movement metric over time; click to seek"
        onClick={(e) => {
          const geom = geomRef.current
          if (!geom) return
          const rect = e.currentTarget.getBoundingClientRect()
          const x = ((e.clientX - rect.left) / rect.width) * geom.width
          const y = ((e.clientY - rect.top) / rect.height) * geom.height
          const t = graphClickTime(geom, x, y)
          if (t !== null) onSeek(t)
        }}
      />
    </div>
  )
}
