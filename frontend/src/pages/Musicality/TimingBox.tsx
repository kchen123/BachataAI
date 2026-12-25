// "Your timing": each dancer's steps against the song's beat grid (GET /api/videos/<id>/timing).
import { useEffect, useRef, useState } from 'react'
import { Badge, Button, Stat } from '../../ui'
import { cssVar, errorMessage, fmt, getTiming, pct, SECTION_NAMES, signedMs, type DancerTiming, type TimingReport } from './api'

export function TimingBox({ videoId }: { videoId: number }) {
  const [status, setStatus] = useState('Uses this video\'s pose analysis and the beat grid.')
  const [report, setReport] = useState<TimingReport | null>(null)

  async function measure() {
    setStatus('Measuring…')
    try {
      const d = await getTiming(videoId)
      setStatus('')
      setReport(d)
    } catch (e) {
      setStatus(errorMessage(e) || 'Could not measure timing.')
    }
  }

  return (
    <div className="mus-timing">
      <div className="mus-row">
        <h4 className="mus-h4 mus-h4--flush">Your timing</h4>
        <Button variant="primary" size="sm" onClick={measure}>
          Check my timing
        </Button>
        <span className="mus-muted">{status}</span>
      </div>
      {report && (
        <>
          {report.dancers.map((x) => (
            <DancerCard key={x.dancer} x={x} />
          ))}
          <ul className="mus-list">
            {report.caveats.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

function DancerCard({ x }: { x: DancerTiming }) {
  const who = `Dancer ${x.dancer + 1}${x.role ? ` (${x.role})` : ''}`
  if (!x.available)
    return (
      <div className="mus-card">
        <h4>{who}</h4>
        <span className="mus-muted">{x.reason}</span>
      </div>
    )
  const secs = Object.entries(x.by_section)
  return (
    <div className="mus-card">
      <h4>
        {who} · musicality {x.score}/100 <Badge tone="warning">estimate</Badge>
      </h4>
      <div className="mus-stats">
        <Stat label="steps on the beat" value={pct(x.on_beat_ratio)} />
        <Stat label="median ms (+ late)" value={signedMs(x.median_offset_ms)} />
        <Stat label="spread ms" value={`±${x.spread_ms}`} />
        <Stat label="taps on 4 / 8" value={x.tap_on_4_8_ratio == null ? '–' : pct(x.tap_on_4_8_ratio)} />
      </div>
      <p className="mus-p">
        Overall you are <b>{x.verdict}</b> across {x.steps} detected steps.
      </p>
      {secs.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Section</th>
                <th className="num">Median</th>
                <th className="num">On beat</th>
                <th className="num">Steps</th>
              </tr>
            </thead>
            <tbody>
              {secs.map(([k, v]) => (
                <tr key={k}>
                  <td>{SECTION_NAMES[k] || k}</td>
                  <td className="num mus-mono">{signedMs(v.median_ms)} ms</td>
                  <td className="num mus-mono">{pct(v.on_beat_ratio)}</td>
                  <td className="num mus-mono">{v.steps}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mus-small">
        Breaks:{' '}
        {x.breaks.length ? (
          x.breaks.map((b, i) => (
            <span key={i}>
              {i > 0 && ' · '}
              {fmt(b.start)} {b.marked ? <Badge tone="success">marked</Badge> : <Badge tone="warning">danced through</Badge>}
            </span>
          ))
        ) : (
          <span className="mus-muted">no breaks in this song</span>
        )}
      </p>
      <OffsetHistogram offsets={x.events.filter((e) => e.type === 'step').map((e) => e.offset_ms)} />
    </div>
  )
}

/** Step offsets from the nearest beat, -250..+250 ms in 20 ms bins; ±70 ms counts as on the beat. */
function OffsetHistogram({ offsets }: { offsets: number[] }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current
    if (!c) return
    const draw = () => {
      const dpr = window.devicePixelRatio || 1
      const w = c.clientWidth
      const h = c.clientHeight
      if (!w || !h) return
      c.width = Math.round(w * dpr)
      c.height = Math.round(h * dpr)
      const ctx = c.getContext('2d')
      if (!ctx) return
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)
      const bins = new Array<number>(25).fill(0)
      const lo = -250
      const step = 20
      offsets.forEach((o) => {
        const k = Math.floor((o - lo) / step)
        if (k >= 0 && k < bins.length) bins[k]++
      })
      const mx = Math.max(1, ...bins)
      const bw = w / bins.length
      const on = cssVar('--success', '#00aa46')
      const off = cssVar('--warning', '#e8a317')
      bins.forEach((n, k) => {
        const centre = lo + (k + 0.5) * step
        ctx.fillStyle = Math.abs(centre) <= 70 ? on : off
        ctx.fillRect(k * bw + 1, h - 14 - (n / mx) * (h - 20), bw - 2, (n / mx) * (h - 20))
      })
      ctx.fillStyle = cssVar('--text-3', '#8a8d9c')
      ctx.font = '10px sans-serif'
      ctx.fillText('early', 2, h - 2)
      ctx.fillText('on the beat', w / 2 - 26, h - 2)
      ctx.fillText('late', w - 22, h - 2)
    }
    draw()
    const ro = new ResizeObserver(draw)
    ro.observe(c)
    return () => ro.disconnect()
  }, [offsets])
  return <canvas ref={ref} className="mus-hist" aria-label="Step timing histogram" />
}
