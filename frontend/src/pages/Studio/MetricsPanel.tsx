// Metrics under the video: a speed graph per person (click to seek, playhead follows the video)
// the current joint angles, and the Movement tab (M1 movement intelligence, MovementPanel.tsx).
// Series colours are the skeleton colours, so a line matches its dancer.
import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Tabs } from '../../ui'
import { closestAngles, JOINT_ANGLES, type Metrics } from './metrics'
import { MovementTab } from './MovementPanel'
import type { MovementState } from './useMovement'
import { cfg, type AppConfig } from './pose'

type Tab = 'speed' | 'angles' | 'movement'

export function MetricsPanel({
  metrics,
  videoRef,
  config,
  colours,
  movement,
}: {
  metrics: Metrics
  videoRef: RefObject<HTMLVideoElement | null>
  config: AppConfig | undefined
  colours: string[]
  /** Movement analysis state (owned by the player, which also draws its overlays). */
  movement?: MovementState
}) {
  const [tab, setTab] = useState<Tab>('speed')
  const movementColours = useMemo(() => ({ lead: colours[0], follow: colours[1], idx: colours }), [colours])
  const multi = metrics.persons.length > 1
  const names = metrics.persons.map((_, i) => `Person ${i + 1}`)

  return (
    <section className="studio-metrics" aria-label="Metrics">
      <div className="studio-metrics__head">
        <Tabs
          flush
          value={tab}
          onChange={setTab}
          items={[
            { key: 'speed', label: 'Speed' },
            { key: 'angles', label: 'Angles' },
            ...(movement ? [{ key: 'movement' as const, label: 'Movement' }] : []),
          ]}
        />
        {multi && tab !== 'movement' && (
          <span className="studio-metrics__legend">
            {names.map((n, i) => (
              <span key={n} className="studio-legend">
                <span className="studio-legend__swatch" style={{ background: colours[i] }} />
                {n}
              </span>
            ))}
          </span>
        )}
      </div>
      <div className="studio-metrics__body">
        {tab === 'movement' && movement ? (
          <MovementTab
            movement={movement}
            videoRef={videoRef}
            colours={movementColours}
          />
        ) : tab === 'speed' ? (
          <SpeedGraph metrics={metrics} videoRef={videoRef} config={config} colours={colours} />
        ) : (
          <AnglesGrid metrics={metrics} videoRef={videoRef} colours={colours} names={multi ? names : null} />
        )}
      </div>
    </section>
  )
}

const token = (el: Element, name: string, fallback: string) => getComputedStyle(el).getPropertyValue(name).trim() || fallback

function SpeedGraph({
  metrics,
  videoRef,
  config,
  colours,
}: {
  metrics: Metrics
  videoRef: RefObject<HTMLVideoElement | null>
  config: AppConfig | undefined
  colours: string[]
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const sg = (config?.speed_graph ?? {}) as Record<string, unknown>
  const sgPad = (sg.padding ?? {}) as Record<string, number | undefined>
  const height = cfg(config, 'speed_graph', 'height', 120)
  const lineWidth = cfg(config, 'speed_graph', 'line_width', 1.5)
  const pad = { l: sgPad.left || 40, r: sgPad.right || 10, t: sgPad.top || 10, b: sgPad.bottom || 20 }
  const padKey = `${pad.l},${pad.r},${pad.t},${pad.b}`

  useEffect(() => {
    const canvas = canvasRef.current
    const video = videoRef.current
    if (!canvas || !video) return
    const [l, r, t, b] = padKey.split(',').map(Number)
    const graph = document.createElement('canvas') // the graph without the playhead
    let width = 0
    let dpr = 1
    let maxTime = 60
    let lastTime = -1
    let raf = 0

    function drawGraph() {
      const parent = canvas!.parentElement
      width = parent ? parent.clientWidth : 0
      dpr = window.devicePixelRatio || 1
      maxTime = video!.duration || 60
      for (const c of [canvas!, graph]) {
        c.width = Math.round(width * dpr)
        c.height = Math.round(height * dpr)
      }
      canvas!.style.width = `${width}px`
      canvas!.style.height = `${height}px`
      const ctx = graph.getContext('2d')!
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const w = width
      const h = height
      const plotW = w - l - r
      const plotH = h - t - b

      let maxSpeed = 0
      for (const p of metrics.persons) for (const s of p.speeds) if (s.speed > maxSpeed) maxSpeed = s.speed
      if (maxSpeed === 0) maxSpeed = 1

      ctx.fillStyle = token(canvas!, '--surface-sunken', 'transparent')
      ctx.fillRect(0, 0, w, h)

      ctx.strokeStyle = token(canvas!, '--chart-grid', 'rgba(128,128,128,0.3)')
      ctx.lineWidth = 0.5
      for (let i = 0; i <= 4; i++) {
        const y = t + (plotH * i) / 4
        ctx.beginPath()
        ctx.moveTo(l, y)
        ctx.lineTo(w - r, y)
        ctx.stroke()
      }

      metrics.persons.forEach((p, pi) => {
        if (p.speeds.length < 2) return
        ctx.strokeStyle = colours[pi] ?? colours[colours.length - 1]
        ctx.lineWidth = lineWidth
        ctx.lineJoin = 'round'
        ctx.beginPath()
        p.speeds.forEach((s, i) => {
          const x = l + (s.t / maxTime) * plotW
          const y = t + (1 - s.speed / maxSpeed) * plotH
          if (i === 0) ctx.moveTo(x, y)
          else ctx.lineTo(x, y)
        })
        ctx.stroke()
      })

      const mono = token(canvas!, '--mono', 'monospace')
      ctx.fillStyle = token(canvas!, '--text-3', 'gray')
      ctx.font = `10px ${mono}`
      ctx.textAlign = 'center'
      const step = maxTime > 120 ? 30 : maxTime > 60 ? 15 : maxTime > 30 ? 10 : 5
      for (let s = 0; s <= maxTime; s += step) ctx.fillText(`${s}s`, l + (s / maxTime) * plotW, h - 5)

      ctx.save()
      ctx.translate(12, h / 2)
      ctx.rotate(-Math.PI / 2)
      ctx.fillText('speed', 0, 0)
      ctx.restore()
      lastTime = -1
    }

    function drawPlayhead() {
      const time = video!.currentTime
      if (time === lastTime) return
      lastTime = time
      const ctx = canvas!.getContext('2d')!
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, canvas!.width, canvas!.height)
      ctx.drawImage(graph, 0, 0)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const x = l + (time / maxTime) * (width - l - r)
      ctx.strokeStyle = token(canvas!, '--danger', 'red')
      ctx.lineWidth = 1.5
      ctx.beginPath()
      ctx.moveTo(x, t)
      ctx.lineTo(x, height - b)
      ctx.stroke()
    }

    const loop = () => {
      drawPlayhead()
      raf = requestAnimationFrame(loop)
    }
    const redraw = () => {
      drawGraph()
      drawPlayhead()
    }

    redraw()
    raf = requestAnimationFrame(loop)
    const ro = new ResizeObserver(redraw)
    if (canvas.parentElement) ro.observe(canvas.parentElement)
    const themeObs = new MutationObserver(redraw)
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    video.addEventListener('durationchange', redraw)

    // Click to seek
    const onClick = (e: MouseEvent) => {
      const rect = canvas.getBoundingClientRect()
      const time = ((e.clientX - rect.left - l) / (width - l - r)) * maxTime
      if (time >= 0 && time <= maxTime) video.currentTime = time
    }
    canvas.addEventListener('click', onClick)

    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      themeObs.disconnect()
      video.removeEventListener('durationchange', redraw)
      canvas.removeEventListener('click', onClick)
    }
  }, [metrics, videoRef, colours, height, lineWidth, padKey])

  return (
    <div className="studio-speed">
      <canvas ref={canvasRef} className="studio-speed__canvas" aria-label="Speed over time; click to seek" />
    </div>
  )
}

function AnglesGrid({
  metrics,
  videoRef,
  colours,
  names,
}: {
  metrics: Metrics
  videoRef: RefObject<HTMLVideoElement | null>
  colours: string[]
  names: string[] | null
}) {
  const [time, setTime] = useState(0) // set from the video on the first animation frame

  // Follow the video: re-render only when the closest sample changes
  useEffect(() => {
    let raf = 0
    let key = ''
    const loop = () => {
      const t = videoRef.current?.currentTime ?? 0
      const next = metrics.persons.map((p) => closestAngles(p.angles, t)?.t ?? '').join('|')
      if (next !== key) {
        key = next
        setTime(t)
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [metrics, videoRef])

  return (
    <div className="studio-angles">
      {metrics.persons.map((p, pi) => {
        const sample = closestAngles(p.angles, time)
        return (
          <div key={pi} className="studio-angles__person">
            {names && (
              <div className="studio-angles__label">
                <span className="studio-legend__swatch" style={{ background: colours[pi] }} />
                {names[pi]}
              </div>
            )}
            <div className="studio-angles__grid">
              {JOINT_ANGLES.map((j) => {
                const v = sample?.values[j.name]
                return (
                  <div key={j.name} className="studio-angles__cell">
                    <span className="studio-angles__name">{j.name}</span>
                    <span className="studio-angles__value">{v !== null && v !== undefined ? `${v}°` : '--'}</span>
                  </div>
                )
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}
