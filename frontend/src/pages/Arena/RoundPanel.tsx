// One drawn round: what was drawn, the round clock (5-second countdown, then the music: the
// procedural PASO rhythm, or the soundtrack of the video the song was analysed from), the
// "after dancing" form (linked video, self scores, challenge tick, notes) and the rubric.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Metronome } from '../../lib/pasoAudio'
import { Badge, Button, Card } from '../../ui'
import {
  CHALLENGE,
  CRIT,
  dash,
  errorMessage,
  mmss,
  musicalityResult,
  patchRun,
  scoreRun,
  SRC_TONE,
  useRefresh,
  useVideos,
  type CritKey,
  type Rubric,
  type Run,
  type SelfScores,
  type Song,
} from './api'

const READY = 'Press Start: a 5-second countdown, then the music.'

const playNoteFor = (s: Song) =>
  s.type === 'rhythm'
    ? 'Procedural PASO rhythm, with surprise breaks.'
    : s.playable
      ? 'Plays the soundtrack of the video this song was analysed from.'
      : 'Play this song yourself, then press Start to run the clock.'

type Slider = { value: number; set: boolean }

export function RoundPanel({ run, onScored }: { run: Run; onScored: (runId: number) => void }) {
  const s = run.song || {}
  const c = run.challenge || {}
  const limit = c.time_limit_sec || 90
  const refresh = useRefresh()
  const videos = useVideos().data ?? []

  // ── Clock ──────────────────────────────────────────────────────────────────
  const [count, setCount] = useState<string | number>('–')
  const [info, setInfo] = useState(READY)
  const [clock, setClock] = useState('0:00')
  const [playNote, setPlayNote] = useState(() => playNoteFor(s))
  const songRef = useRef<HTMLVideoElement>(null)
  const timer = useRef<ReturnType<typeof setInterval> | null>(null)
  const raf = useRef<number | null>(null)
  const met = useRef<Metronome | null>(null)
  const alive = useRef(true)

  function stop() {
    if (timer.current) clearInterval(timer.current)
    timer.current = null
    if (raf.current !== null) cancelAnimationFrame(raf.current)
    raf.current = null
    met.current?.stop()
    met.current = null
    const v = songRef.current
    if (v && !v.paused) v.pause()
  }

  // Leaving the round (or the page) stops the clock and the music
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      stop()
    }
  }, [])

  async function start() {
    stop()
    let grid: { beats?: number[]; counts?: (number | string)[] } | null = null
    if (s.type === 'song' && s.analysis_id) {
      try {
        grid = (await musicalityResult(s.analysis_id)).result || null
      } catch {
        grid = null
      }
    }
    if (!alive.current) return
    let n = 5
    setInfo('Get ready…')
    setCount(n)
    timer.current = setInterval(() => {
      n--
      if (n > 0) return setCount(n)
      if (timer.current) clearInterval(timer.current)
      timer.current = null
      play(grid)
    }, 1000)
  }

  function play(grid: { beats?: number[]; counts?: (number | string)[] } | null) {
    const t0 = performance.now()
    setInfo('Dance!')
    if (s.type === 'rhythm') {
      try {
        const m = new Metronome()
        m.onBeat = ({ count: k, silent }) => setCount(silent ? 'break' : k)
        const bpm = s.bpm || 125
        m.start({ bpm, mode: 'rhythm', breaks: s.breaks || [], beats: Math.ceil((limit * bpm) / 60) })
        met.current = m
      } catch (e) {
        setPlayNote(errorMessage(e))
      }
    } else if (s.playable && s.video_id) {
      const v = songRef.current
      if (v) {
        v.src = `/media/video/${s.video_id}`
        v.currentTime = 0
        v.play().catch(() => setPlayNote('The browser blocked playback: play the song yourself.'))
      }
    }
    const tick = () => {
      const el = (performance.now() - t0) / 1000
      setClock(`${mmss(el)} / ${mmss(limit)}`)
      if (s.type === 'song' && grid?.beats) {
        const t = s.playable ? (songRef.current?.currentTime ?? 0) : el
        let i = -1
        for (let k = 0; k < grid.beats.length && grid.beats[k] <= t; k++) i = k
        setCount(i >= 0 && grid.counts ? grid.counts[i] : '–')
      } else if (s.type === 'song') {
        setCount('♪')
      }
      if (el >= limit) {
        stop()
        setInfo('Time! Upload your video in Studio, then link it here.')
        return
      }
      raf.current = requestAnimationFrame(tick)
    }
    raf.current = requestAnimationFrame(tick)
  }

  // ── After dancing ──────────────────────────────────────────────────────────
  const selfs = run.self_scores || {}
  const [videoId, setVideoId] = useState(run.video_id != null ? String(run.video_id) : '')
  const [sliders, setSliders] = useState<Record<CritKey, Slider>>(
    () =>
      Object.fromEntries(
        CRIT.map(([k]) => [k, selfs[k] != null ? { value: selfs[k] as number, set: true } : { value: 5, set: false }]),
      ) as Record<CritKey, Slider>,
  )
  const [challengeDone, setChallengeDone] = useState(!!selfs.challenge_done)
  const [notes, setNotes] = useState(run.notes || '')
  const [status, setStatus] = useState('')

  function selfScores(): SelfScores {
    const out: SelfScores = {}
    for (const [k] of CRIT) if (sliders[k].set) out[k] = sliders[k].value
    out.challenge_done = challengeDone
    return out
  }

  async function save() {
    try {
      await patchRun(run.id, { video_id: videoId || null, self_scores: selfScores(), notes })
      setStatus('Saved.')
      return true
    } catch (e) {
      setStatus(errorMessage(e))
      return false
    }
  }

  async function score() {
    if (!(await save())) return
    setStatus('Scoring…')
    try {
      const r = await scoreRun(run.id)
      setStatus('Scored.')
      await refresh()
      onScored(r.id)
    } catch (e) {
      setStatus(errorMessage(e))
    }
  }

  return (
    <Card
      title={`Round ${run.round_no}`}
      actions={
        <Badge tone="accent">
          {c.stage || 'prelim'} · {mmss(limit)}
        </Badge>
      }
    >
      <div className="arena-grid-2">
        <div>
          <dl className="arena-kv">
            <dt>Music</dt>
            <dd>
              <b>{s.title}</b>
              {s.bpm ? ` · ${Math.round(s.bpm)} BPM` : ''}
            </dd>
            <dt>Role</dt>
            <dd>{c.role}</dd>
            <dt>Spotlight challenge</dt>
            <dd>
              <b>{c.text}</b>
            </dd>
            <dt>Time limit</dt>
            <dd>{mmss(limit)}</dd>
            {s.note && (
              <>
                <dt>Note</dt>
                <dd>{s.note}</dd>
              </>
            )}
          </dl>
          <div className="arena-clock">
            <div className="arena-clock__count">{count}</div>
            <div className="arena-muted">{info}</div>
            <div className="arena-clock__time">{clock}</div>
          </div>
          <div className="arena-row" style={{ marginTop: 'var(--sp-2)' }}>
            <Button variant="primary" size="sm" onClick={start}>
              Start
            </Button>
            <Button size="sm" onClick={stop}>
              Stop
            </Button>
            <span className="arena-muted">{playNote}</span>
          </div>
          <video ref={songRef} hidden preload="none" playsInline />
        </div>

        <div>
          <h4 className="arena-h4">After dancing</h4>
          <div className="arena-form">
            <label className="field">
              <span>
                Video of this round (upload it in <Link to="/studio">Studio</Link>, then refresh)
              </span>
              <select className="input" value={videoId} onChange={(e) => setVideoId(e.target.value)}>
                <option value="">Choose a video…</option>
                {videos.map((v) => (
                  <option key={v.id} value={String(v.id)}>
                    {v.title || `Video ${v.id}`}
                    {v.has_pose ? '' : ' (not analysed yet)'}
                  </option>
                ))}
                {videoId && !videos.some((v) => String(v.id) === videoId) && <option value={videoId}>Video {videoId}</option>}
              </select>
            </label>
            {CRIT.map(([k, label]) => (
              <label key={k} className="field">
                <span>
                  {label} (self) <b>{sliders[k].set ? sliders[k].value : '–'}</b>
                </span>
                <input
                  type="range"
                  min={0}
                  max={10}
                  step={0.5}
                  value={sliders[k].value}
                  onChange={(e) => setSliders((o) => ({ ...o, [k]: { value: Number(e.target.value), set: true } }))}
                />
              </label>
            ))}
            <label className="arena-check">
              <input type="checkbox" checked={challengeDone} onChange={(e) => setChallengeDone(e.target.checked)} /> I completed the spotlight
              challenge
            </label>
            <textarea
              className="input arena-textarea"
              rows={2}
              maxLength={4000}
              placeholder="Notes: what felt good, what to fix"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
            <div className="arena-row">
              <Button size="sm" onClick={save}>
                Save
              </Button>
              <Button variant="primary" size="sm" onClick={score}>
                Save and score
              </Button>
              <span className="arena-muted">{status}</span>
            </div>
          </div>
        </div>
      </div>
      {run.rubric && <RubricView rb={run.rubric} />}
    </Card>
  )
}

function RubricView({ rb }: { rb: Rubric }) {
  const [tone, text] = CHALLENGE[rb.challenge?.status ?? ''] ?? [undefined, '']
  return (
    <div style={{ marginTop: 'var(--sp-3)' }}>
      <div className="arena-stats">
        <div className="stat">
          <span className="stat__label">Practice total /100</span>
          <span className="stat__value">{dash(rb.total)}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Confidence</span>
          <span className="stat__value">{rb.confidence}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Measured criteria</span>
          <span className="stat__value">{rb.measured_criteria}/5</span>
        </div>
      </div>
      <div className="table-wrap" style={{ marginTop: 'var(--sp-2)' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Criterion</th>
              <th>Score /10</th>
              <th>Source</th>
              <th>Formula</th>
            </tr>
          </thead>
          <tbody>
            {CRIT.map(([k]) => {
              const cr = rb.criteria[k] || ({} as Partial<Rubric['criteria'][string]>)
              return (
                <tr key={k}>
                  <td>{cr.label}</td>
                  <td>
                    <b>{dash(cr.score)}</b>
                    <div className="arena-bar">
                      <span style={{ width: `${(cr.score || 0) * 10}%` }} />
                    </div>
                  </td>
                  <td>
                    <Badge tone={SRC_TONE[cr.source ?? '']}>{cr.source}</Badge>
                  </td>
                  <td className="arena-muted">{cr.formula}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="arena-p">
        {text && <Badge tone={tone}>{text}</Badge>} <span className="arena-small">{rb.challenge?.evidence}</span>
      </p>
      {!!rb.quality_flags?.length && <p className="arena-p arena-muted">Data quality: {rb.quality_flags.join(', ')}</p>}
      <p className="arena-p arena-muted">
        <span className="arena-estimate">estimate</span> {rb.note}
      </p>
    </div>
  )
}
