// Compare: play two of the user's videos together (side by side or as a ghost overlay), keep them in
// sync with an adjustable offset for B, align them on beat 1 from Musicality, and compare the body
// mechanics of two analysed performances (DTW). Port of core/templates/studio_compare.html.
// /studio/compare?a=<id>&b=<id>
import { useQuery } from '@tanstack/react-query'
import { ArrowLeftRight, Pause, Play, StepBack, StepForward } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api/client'
import { TopbarSlot } from '../../layout/AppShell'
import { Breadcrumbs, Button, Card, Segmented, Toolbar } from '../../ui'
import { getMusicGrid, getStudioLibrary, type StudioVideoCard } from '../Studio/api'
import { firstOne, fmt } from '../Studio/pro'
import '../Studio/studio.css'
import './compare.css'

const FPS = 30
const SPEEDS = [0.25, 0.5, 0.75, 1]

type Side = 'A' | 'B'
type Layout = 'side' | 'overlay'

type DancerCompare = {
  video_id: number
  dancer: number
  dancers: number
  reliability: Record<string, string> | string | null
  summary: Record<string, unknown>
}

type CompareResult = {
  metrics?: unknown[]
  dtw_distance: number | null
  mean_abs_difference?: Record<string, number>
  note?: string
  a: DancerCompare
  b: DancerCompare
}

const NAMES: Record<string, string> = {
  'angle.left_knee': 'Left knee angle',
  'angle.right_knee': 'Right knee angle',
  'angle.left_elbow': 'Left elbow angle',
  'angle.right_elbow': 'Right elbow angle',
  'torso.inclination': 'Torso lean',
  'vertical.hip': 'Hip height (bounce)',
}
const UNITS: Record<string, string> = { 'vertical.hip': 'body units' }

/** Music grid for one side; no analysis (404) or any error is just "no grid". */
function useMusic(id: number | null) {
  return useQuery({
    queryKey: ['studio', 'music-grid', id],
    queryFn: () => getMusicGrid(id!).catch(() => null),
    enabled: !!id,
    staleTime: 60_000,
  }).data
}

const reliabilityText = (r: DancerCompare['reliability']) => {
  if (r === null || r === undefined) return '–'
  if (typeof r === 'string') return r
  const weak = Object.entries(r).filter(([, v]) => v !== 'ok')
  return weak.length ? weak.map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`).join(', ') : 'ok'
}

const cell = (v: unknown) => (v === null || v === undefined ? '–' : String(v))
const sub = (s: Record<string, unknown>, group: string, key: string) => (s[group] as Record<string, unknown> | undefined)?.[key]

export default function ComparePage() {
  const [search, setSearch] = useSearchParams()
  const pick = { A: search.get('a') ?? '', B: search.get('b') ?? '' }
  const library = useQuery({ queryKey: ['studio', 'all-videos'], queryFn: () => getStudioLibrary() })
  const lib = library.data?.videos ?? []
  const byId = (id: string): StudioVideoCard | null => (id ? (lib.find((v) => String(v.id) === id) ?? null) : null)
  const vA = byId(pick.A)
  const vB = byId(pick.B)
  const musicA = useMusic(vA?.id ?? null)
  const musicB = useMusic(vB?.id ?? null)

  const refA = useRef<HTMLVideoElement>(null)
  const refB = useRef<HTMLVideoElement>(null)
  const timeRef = useRef<HTMLSpanElement>(null)
  const scrubRef = useRef<HTMLInputElement>(null)
  const [offset, setOffset] = useState(0)
  const offsetRef = useRef(0)
  const [paused, setPaused] = useState(true)
  const [speed, setSpeed] = useState(1)
  const [mirror, setMirror] = useState({ A: false, B: false })
  const [soundB, setSoundB] = useState(false)
  const [layout, setLayout] = useState<Layout>('side')
  const [msg, setMsg] = useState('')
  const [dancerA, setDancerA] = useState('0')
  const [dancerB, setDancerB] = useState('0')
  const [result, setResult] = useState<{ state: 'idle' | 'busy' | 'error' | 'done'; text?: string; data?: CompareResult }>({ state: 'idle' })

  useEffect(() => {
    document.title = 'Compare · Paso'
  }, [])
  useEffect(() => {
    offsetRef.current = offset
  }, [offset])

  const setPicks = (a: string, b: string) =>
    setSearch(
      () => {
        const next = new URLSearchParams()
        next.set('a', a)
        next.set('b', b)
        return next
      },
      { replace: true },
    )

  // ── Playback ──────────────────────────────────────────────────────────────
  const A = () => refA.current
  const B = () => refB.current
  const seek = (t: number) => {
    const a = A()
    const b = B()
    if (a) a.currentTime = Math.max(0, t)
    if (b && b.src) b.currentTime = Math.max(0, t + offsetRef.current)
  }
  const toggle = () => {
    const a = A()
    const b = B()
    if (!a) return
    if (a.paused) {
      if (b && b.src) {
        b.currentTime = Math.max(0, a.currentTime + offsetRef.current)
        b.play().catch(() => {})
      }
      a.play().catch(() => {})
    } else {
      a.pause()
      b?.pause()
    }
  }
  const step = (frames: number) => {
    const a = A()
    if (!a) return
    a.pause()
    B()?.pause()
    seek(a.currentTime + frames / FPS)
  }
  const applyOffset = (next: number) => {
    offsetRef.current = next
    setOffset(next)
    const a = A()
    const b = B()
    if (a && b && b.src) b.currentTime = Math.max(0, a.currentTime + next)
  }
  const nudge = (d: number) => applyOffset(offsetRef.current + d)
  const alignHere = () => {
    const a = A()
    const b = B()
    if (!a || !b) return
    const next = b.currentTime - a.currentTime
    offsetRef.current = next
    setOffset(next)
    setMsg('B is locked ' + next.toFixed(2) + ' s from A')
  }
  const alignBeats = () => {
    const a = firstOne(musicA)
    const b = firstOne(musicB)
    if (a === null || b === null) return setMsg('Both songs need a Musicality analysis first.')
    offsetRef.current = b - a
    setOffset(b - a)
    seek(A()?.currentTime ?? 0)
    setMsg('Aligned on count 1 (estimate)')
  }
  const swap = () => {
    applyOffset(-offsetRef.current)
    setPicks(pick.B, pick.A)
  }

  // Speed and sound follow the controls
  useEffect(() => {
    if (refA.current) refA.current.playbackRate = speed
    if (refB.current) refB.current.playbackRate = speed
  }, [speed, vA?.url, vB?.url])
  useEffect(() => {
    if (refA.current) refA.current.muted = soundB
    if (refB.current) refB.current.muted = !soundB
  }, [soundB, vA?.url, vB?.url])

  // Keep B in step with A, and the clock and scrubber with A
  useEffect(() => {
    let raf = 0
    const loop = () => {
      const a = refA.current
      const b = refB.current
      if (a) {
        if (!a.paused && b && b.src && !b.paused) {
          const want = a.currentTime + offsetRef.current
          if (want >= 0 && Math.abs(b.currentTime - want) > 0.08) b.currentTime = want
        }
        if (timeRef.current) timeRef.current.textContent = fmt(a.currentTime)
        if (scrubRef.current && a.duration) scrubRef.current.value = String(Math.round((a.currentTime / a.duration) * 1000))
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [])

  // Keyboard: Space play / pause, arrows step a frame
  const keyRef = useRef<(e: KeyboardEvent) => void>(() => {})
  useEffect(() => {
    keyRef.current = (e: KeyboardEvent) => {
      const tag = ((e.target as HTMLElement | null)?.tagName || '').toLowerCase()
      if (['input', 'select', 'textarea'].includes(tag)) return
      if (document.querySelector('.modal-backdrop')) return
      if (e.key === ' ') {
        e.preventDefault()
        toggle()
      }
      if (e.key === 'ArrowLeft') {
        e.preventDefault()
        step(-1)
      }
      if (e.key === 'ArrowRight') {
        e.preventDefault()
        step(1)
      }
    }
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keyRef.current(e)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  // ── Movement comparison ───────────────────────────────────────────────────
  async function compare() {
    if (!pick.A || !pick.B) return setResult({ state: 'error', text: 'Choose two videos first.' })
    setResult({ state: 'busy' })
    try {
      const q = new URLSearchParams({ a: pick.A, b: pick.B, dancer_a: dancerA, dancer_b: dancerB })
      const d = await api<CompareResult>(`/api/studio/compare-metrics?${q.toString()}`)
      if (!d.metrics || !d.metrics.length) setResult({ state: 'error', text: 'Not enough comparable joint data in these clips.' })
      else setResult({ state: 'done', data: d })
    } catch (err) {
      setResult({ state: 'error', text: (err as Error).message || 'Comparison failed' })
    }
  }

  const picker = (side: Side) => (
    <label className="field compare-pick">
      Video {side}
      <select
        className="input"
        value={pick[side]}
        onChange={(e) => (side === 'A' ? setPicks(e.target.value, pick.B) : setPicks(pick.A, e.target.value))}
      >
        <option value="">{library.isPending ? 'Loading…' : 'Choose a video…'}</option>
        {lib.map((v) => (
          <option key={v.id} value={String(v.id)}>
            #{v.id} {v.title}
            {v.has_pose ? '' : ' (no pose)'}
          </option>
        ))}
      </select>
    </label>
  )

  const pane = (side: Side, v: StudioVideoCard | null) => (
    <div className="compare-pane">
      <span className="compare-pane__label">{v ? `${side} · ${v.title}` : side}</span>
      <video
        ref={side === 'A' ? refA : refB}
        className="compare-pane__video"
        src={v?.url ?? undefined}
        playsInline
        preload="auto"
        muted={side === 'B'}
        style={mirror[side] ? { transform: 'scaleX(-1)' } : undefined}
        onPlay={side === 'A' ? () => setPaused(false) : undefined}
        onPause={side === 'A' ? () => setPaused(true) : undefined}
      />
    </div>
  )

  const data = result.data
  const rows = data?.mean_abs_difference ? Object.entries(data.mean_abs_difference).sort((x, y) => y[1] - x[1]) : []
  const sa = data?.a.summary ?? {}
  const sb = data?.b.summary ?? {}
  const summaryRows: [string, unknown, unknown][] = data
    ? [
        ['Steps / min', sa.cadence_steps_per_min, sb.cadence_steps_per_min],
        ['Turns', sa.turns, sb.turns],
        ['Hip isolation range', sub(sa, 'isolation_range', 'hip_x_bu'), sub(sb, 'isolation_range', 'hip_x_bu')],
        ['Torso lean (mean °)', sa.torso_inclination_mean_deg, sb.torso_inclination_mean_deg],
        ['Smoothness (hip, LDLJ)', sub(sa, 'smoothness_ldlj', 'hip_centre'), sub(sb, 'smoothness_ldlj', 'hip_centre')],
        ['Data reliability', reliabilityText(data.a.reliability), reliabilityText(data.b.reliability)],
      ]
    : []

  return (
    <div className="compare">
      <TopbarSlot>
        <Breadcrumbs rootName="Studio" rootHref="/studio" crumbs={[{ id: 0, name: 'Compare' }]} href={() => '/studio/compare'} />
      </TopbarSlot>

      <p className="compare-intro">
        Play two of your videos together: an instructor reference against your attempt, or this week against last month. Playback stays in
        sync; nudge the offset of B to line up the first step, or align both on beat 1 if Musicality has analysed the songs.
      </p>

      <Toolbar>
        <div className="toolbar__group compare-picks">
          {picker('A')}
          {picker('B')}
          <Button icon={<ArrowLeftRight />} onClick={swap} title="Swap A and B">
            Swap
          </Button>
        </div>
        <div className="toolbar__group">
          <Segmented
            value={layout}
            onChange={setLayout}
            items={[
              { key: 'side', label: 'Side by side' },
              { key: 'overlay', label: <span title="B drawn at 50% over A">Ghost overlay</span> },
            ]}
          />
        </div>
      </Toolbar>
      {library.isError && <p className="form-error">Could not load your videos: {library.error.message}</p>}

      <div className={`compare-stage${layout === 'overlay' ? ' is-overlay' : ''}`}>
        {pane('A', vA)}
        {pane('B', vB)}
      </div>

      <div className="studio-pro compare-controls">
        <div className="studio-pro__bar">
          <Button size="sm" variant="ghost" icon={<StepBack />} label="Previous frame (←)" onClick={() => step(-1)} />
          <Button size="sm" variant="ghost" icon={paused ? <Play /> : <Pause />} label="Play / pause (Space)" onClick={toggle} />
          <Button size="sm" variant="ghost" icon={<StepForward />} label="Next frame (→)" onClick={() => step(1)} />
          <input
            ref={scrubRef}
            className="compare-scrub"
            type="range"
            min={0}
            max={1000}
            defaultValue={0}
            aria-label="Position"
            onInput={(e) => seek((Number(e.currentTarget.value) / 1000) * (A()?.duration || 0))}
          />
          <span className="studio-pro__time" ref={timeRef}>
            0:00.00
          </span>
          <select
            className="input studio-player__select"
            value={String(speed)}
            onChange={(e) => setSpeed(parseFloat(e.target.value))}
            title="Speed"
            aria-label="Speed"
          >
            {SPEEDS.map((s) => (
              <option key={s} value={String(s)}>
                {s}×
              </option>
            ))}
          </select>
        </div>
        <div className="studio-pro__bar">
          <span className="studio-movement__label">Offset of B</span>
          <Button size="sm" variant="ghost" onClick={() => nudge(-0.1)}>
            −0.1 s
          </Button>
          <Button size="sm" variant="ghost" onClick={() => nudge(-1 / FPS)}>
            −1 f
          </Button>
          <span className="studio-pro__time">{(offset >= 0 ? '+' : '') + offset.toFixed(2)} s</span>
          <Button size="sm" variant="ghost" onClick={() => nudge(1 / FPS)}>
            +1 f
          </Button>
          <Button size="sm" variant="ghost" onClick={() => nudge(0.1)}>
            +0.1 s
          </Button>
          <Button size="sm" variant="ghost" onClick={alignBeats} title="Use Musicality beat grids to line up count 1">
            Align on beat 1
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={alignHere}
            title="Pause both on the same move, then press: B's offset becomes the current difference"
          >
            Lock here
          </Button>
          <span className="studio-pro__sep" />
          {(['A', 'B'] as const).map((s) => (
            <Button
              key={s}
              size="sm"
              variant={mirror[s] ? 'primary' : 'ghost'}
              aria-pressed={mirror[s]}
              onClick={() => setMirror((m) => ({ ...m, [s]: !m[s] }))}
            >
              Mirror {s}
            </Button>
          ))}
          <span className="studio-pro__sep" />
          <label className="studio-check">
            <input type="checkbox" checked={soundB} onChange={(e) => setSoundB(e.target.checked)} />
            Sound from B
          </label>
          <span className="studio-movement__label">{msg}</span>
        </div>
      </div>

      <Card
        title={
          <>
            Movement comparison <span className="studio-pro__estimate">image-plane estimate</span>
          </>
        }
        actions={
          <div className="compare-metrics__actions">
            <label className="studio-check">
              Dancer in A
              <select className="input studio-player__select" value={dancerA} onChange={(e) => setDancerA(e.target.value)}>
                <option value="0">1</option>
                <option value="1">2</option>
              </select>
            </label>
            <label className="studio-check">
              Dancer in B
              <select className="input studio-player__select" value={dancerB} onChange={(e) => setDancerB(e.target.value)}>
                <option value="0">1</option>
                <option value="1">2</option>
              </select>
            </label>
            <Button size="sm" variant="primary" onClick={() => void compare()} disabled={result.state === 'busy'}>
              Compare movement
            </Button>
          </div>
        }
      >
        {result.state === 'idle' && (
          <p className="muted compare-note">
            Both videos need a pose analysis (Analyze in Studio). The comparison time-aligns the two performances (DTW) and lists where the
            body mechanics differ most. Film both from a similar angle for a fair comparison.
          </p>
        )}
        {result.state === 'busy' && <p className="muted compare-note">Comparing…</p>}
        {result.state === 'error' && <p className="muted compare-note">{result.text}</p>}
        {result.state === 'done' && data && (
          <>
            <p className="compare-note">
              Overall shape distance after time alignment (DTW): <b>{cell(data.dtw_distance)}</b>{' '}
              <span className="muted">(lower = more similar; compare against other pairs, not as an absolute score)</span>
            </p>
            <div className="compare-tables">
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Biggest differences</th>
                      <th className="num">Mean |A−B|</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(([m, v]) => (
                      <tr key={m}>
                        <td>{NAMES[m] || m}</td>
                        <td className="num">
                          {v}
                          {UNITS[m] ? ' ' + UNITS[m] : '°'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Summary</th>
                      <th className="num">A</th>
                      <th className="num">B</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summaryRows.map(([label, a, b]) => (
                      <tr key={label}>
                        <td>{label}</td>
                        <td className="num">{cell(a)}</td>
                        <td className="num">{cell(b)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {data.note && <p className="muted compare-note">{data.note}</p>}
          </>
        )}
      </Card>
    </div>
  )
}
