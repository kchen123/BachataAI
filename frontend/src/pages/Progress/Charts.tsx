// Canvas charts for My Progress: one skill's score over time, and the 12-week practice heatmap.
// Colours come from tokens.css and are re-read when the theme changes.
import { useEffect, useRef, type Ref } from 'react'
import type { SeriesPoint } from './api'

const token = (el: Element, name: string, fallback: string) => getComputedStyle(el).getPropertyValue(name).trim() || fallback

/** Size the canvas to its CSS box (device pixels) and redraw on resize and theme change. */
type Draw = (ctx: CanvasRenderingContext2D, w: number, h: number, el: HTMLCanvasElement) => void

function useCanvas(draw: Draw, data: unknown) {
  const ref = useRef<HTMLCanvasElement>(null)
  const drawRef = useRef(draw)
  useEffect(() => {
    drawRef.current = draw
  })
  useEffect(() => {
    const c = ref.current
    if (!c) return
    const redraw = () => {
      const w = c.clientWidth
      const h = c.clientHeight
      const dpr = window.devicePixelRatio || 1
      c.width = Math.round(w * dpr)
      c.height = Math.round(h * dpr)
      const ctx = c.getContext('2d')
      if (!ctx) return
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)
      drawRef.current(ctx, w, h, c)
    }
    redraw()
    const ro = new ResizeObserver(redraw)
    ro.observe(c)
    const mo = new MutationObserver(redraw)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => {
      ro.disconnect()
      mo.disconnect()
    }
  }, [data])
  return ref
}

export function TrendChart({ points, ref: outerRef }: { points: SeriesPoint[]; ref?: Ref<HTMLDivElement> }) {
  const ref = useCanvas((ctx, w, h, el) => {
    const grid = token(el, '--chart-grid', 'rgba(0,0,0,0.08)')
    const text = token(el, '--text-3', '#8a8d9c')
    const line = token(el, '--chart-1', '#257de0')
    const font = `10px ${token(el, '--sans', 'sans-serif')}`
    ctx.strokeStyle = grid
    ctx.fillStyle = text
    ctx.font = font
    ;[0, 50, 100].forEach((v) => {
      const y = h - 18 - (v / 100) * (h - 30)
      ctx.beginPath()
      ctx.moveTo(28, y)
      ctx.lineTo(w, y)
      ctx.stroke()
      ctx.fillText(String(v), 4, y + 3)
    })
    if (!points.length) {
      ctx.fillText('No data for this skill yet', w / 2 - 60, h / 2)
      return
    }
    const X = (i: number) => 36 + (points.length === 1 ? (w - 50) / 2 : (i / (points.length - 1)) * (w - 50))
    const Y = (v: number) => h - 18 - (v / 100) * (h - 30)
    ctx.strokeStyle = line
    ctx.lineWidth = 2
    ctx.lineJoin = 'round'
    ctx.beginPath()
    points.forEach((p, i) => (i ? ctx.lineTo(X(i), Y(p.score)) : ctx.moveTo(X(i), Y(p.score))))
    ctx.stroke()
    ctx.fillStyle = line
    points.forEach((p, i) => {
      ctx.beginPath()
      ctx.arc(X(i), Y(p.score), 3, 0, Math.PI * 2)
      ctx.fill()
    })
    ctx.fillStyle = text
    ctx.fillText(points[0].date, 30, h - 3)
    if (points.length > 1) ctx.fillText(points[points.length - 1].date, w - 64, h - 3)
  }, points)
  return (
    <div ref={outerRef}>
      <canvas ref={ref} className="fx-chart" aria-label="Score over time" />
    </div>
  )
}

export function PracticeHeatmap({ days }: { days: { date: string; minutes: number }[] }) {
  const ref = useCanvas((ctx, w, h, el) => {
    const text = token(el, '--text-3', '#8a8d9c')
    const on = token(el, '--chart-1', '#257de0')
    const off = token(el, '--chart-shade', 'rgba(120,120,120,0.12)')
    const weeks = Math.max(1, Math.ceil(days.length / 7))
    const cell = Math.max(2, Math.min((w - 30) / weeks, (h - 10) / 7) - 2)
    const mx = Math.max(30, ...days.map((d) => d.minutes))
    ctx.fillStyle = text
    ctx.font = `9px ${token(el, '--sans', 'sans-serif')}`
    ;['M', 'W', 'F'].forEach((l, i) => ctx.fillText(l, 2, 10 + i * 2 * (cell + 2) + cell / 2))
    days.forEach((d, i) => {
      const x = 20 + Math.floor(i / 7) * (cell + 2)
      const y = 2 + (i % 7) * (cell + 2)
      if (d.minutes) {
        ctx.fillStyle = on
        ctx.globalAlpha = 0.25 + 0.75 * Math.min(1, d.minutes / mx)
      } else {
        ctx.fillStyle = off
        ctx.globalAlpha = 1
      }
      ctx.fillRect(x, y, cell, cell)
    })
    ctx.globalAlpha = 1
  }, days)
  return <canvas ref={ref} className="fx-chart prog-heat" aria-label="Minutes practised per day, last 12 weeks" />
}
