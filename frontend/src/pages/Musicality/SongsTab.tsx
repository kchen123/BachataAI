// Songs: analyse a video's soundtrack (or a local file) in the browser, list the analysed songs, and play
// one along with its beat grid, 1-8 count, sections and breaks; check a dancer's timing against it.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pause, Play, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { analyseFile, analyseVideo } from '../../lib/pasoAudio'
import { Badge, Button, Card, ConfirmDialog, NameDialog, Stat } from '../../ui'
import {
  beatIndex,
  cssVar,
  deleteSong,
  errorMessage,
  fmt,
  getLibrary,
  getSong,
  getSongs,
  patchSong,
  SECTION_VARS,
  type Song,
} from './api'
import { TimingBox } from './TimingBox'

const songsKey = ['musicality', 'songs'] as const
const libraryKey = ['musicality', 'library'] as const

type AudioCtor = typeof AudioContext
const newAudioContext = () => {
  const w = window as unknown as { AudioContext?: AudioCtor; webkitAudioContext?: AudioCtor }
  const AC = w.AudioContext || w.webkitAudioContext
  return AC ? new AC() : null
}

export function SongsTab() {
  const qc = useQueryClient()
  const [params] = useSearchParams()
  const library = useQuery({ queryKey: libraryKey, queryFn: getLibrary })
  const songs = useQuery({ queryKey: songsKey, queryFn: getSongs })
  const lib = library.data ?? []

  const [videoId, setVideoId] = useState(() => params.get('video') ?? '')
  const [file, setFile] = useState<File | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [cur, setCur] = useState<Song | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [removing, setRemoving] = useState<number | null>(null)
  // The last analysed local file, so its song can be played without choosing the file again
  const [lastFile, setLastFile] = useState<{ id: number; url: string } | null>(null)
  const lastFileUrl = useRef<string | null>(null)
  const detailRef = useRef<HTMLDivElement>(null)
  const scrollOnOpen = useRef(false)

  const refreshSongs = () => qc.invalidateQueries({ queryKey: songsKey })

  function show(song: Song) {
    scrollOnOpen.current = true
    setCur(song)
  }
  const open = (id: number) =>
    getSong(id).then(show, () => {
      /* gone or not yours: keep the current view */
    })

  useEffect(() => {
    if (cur && scrollOnOpen.current) {
      scrollOnOpen.current = false
      detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }, [cur])

  // ?video=<id>: open that video's song if it has one (otherwise the video is preselected above)
  const preset = useRef(false)
  useEffect(() => {
    if (preset.current || !songs.data) return
    preset.current = true
    const v = Number(params.get('video'))
    if (!v) return
    const s = songs.data.find((x) => x.video_id === v)
    if (s) void getSong(s.id).then(show, () => {})
  }, [songs.data, params])

  useEffect(
    () => () => {
      if (lastFileUrl.current) URL.revokeObjectURL(lastFileUrl.current)
    },
    [],
  )

  async function onAnalyseVideo() {
    const id = Number(videoId)
    if (!id) return setStatus('Choose a video first.')
    const v = lib.find((x) => x.id === id)
    setBusy(true)
    try {
      const res = await analyseVideo(id, v?.title ?? undefined, setStatus)
      setStatus(res.served_from_cache ? 'Already analysed: loaded.' : 'Done.')
      await refreshSongs()
      await open(res.id)
    } catch (e) {
      setStatus(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  async function onAnalyseFile() {
    if (!file) return setStatus('Choose a file first.')
    setBusy(true)
    try {
      const res = await analyseFile(file, undefined, setStatus)
      if (lastFileUrl.current) URL.revokeObjectURL(lastFileUrl.current)
      const url = URL.createObjectURL(file)
      lastFileUrl.current = url
      setLastFile({ id: res.id, url })
      setStatus('Done.')
      await refreshSongs()
      await open(res.id)
    } catch (e) {
      setStatus(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  async function rename(title: string) {
    if (!cur) return
    await patchSong(cur.id, { title })
    setCur({ ...cur, title })
    void refreshSongs()
  }

  async function remove(id: number) {
    await deleteSong(id)
    if (cur?.id === id) setCur(null)
    void refreshSongs()
  }

  const list = songs.data ?? []

  return (
    <div className="mus-stack">
      <p className="mus-intro">
        Find the beat, the 1–8 count, breaks and sections of the music in your videos, then see how your steps line up with it.
        Your browser decodes the soundtrack and sends a low-quality mono copy for analysis. PASO stores only the result (beat
        times, counts and sections), never the audio.
      </p>

      <Card title="Analyse a song" actions={<span className="mus-muted">{status}</span>}>
        <div className="mus-row">
          <select className="input mus-select" value={videoId} onChange={(e) => setVideoId(e.target.value)} aria-label="Video">
            <option value="">Choose one of your videos…</option>
            {lib.map((v) => (
              <option key={v.id} value={v.id}>
                #{v.id} {v.title}
              </option>
            ))}
          </select>
          <Button variant="primary" size="sm" disabled={busy} onClick={onAnalyseVideo}>
            Analyse soundtrack
          </Button>
          <span className="mus-muted">or</span>
          <input
            type="file"
            accept="audio/*,video/*"
            className="mus-file"
            aria-label="Audio or video file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <Button size="sm" disabled={busy} onClick={onAnalyseFile}>
            Analyse file
          </Button>
        </div>
      </Card>

      <section>
        <h3 className="mus-section-title">Your songs</h3>
        <div className="table-wrap">
          <table className="table table--clickable">
            <thead>
              <tr>
                <th className="num">#</th>
                <th>Title</th>
                <th className="num">BPM</th>
                <th>Length</th>
                <th>Sections</th>
                <th className="num">Breaks</th>
                <th>Video</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {songs.isPending ? (
                <tr>
                  <td colSpan={8} className="mus-empty-row">
                    Loading…
                  </td>
                </tr>
              ) : !list.length ? (
                <tr>
                  <td colSpan={8} className="mus-empty-row">
                    No songs yet. Analyse a video's soundtrack above.
                  </td>
                </tr>
              ) : (
                list.map((s) => (
                  <tr key={s.id} className={cur?.id === s.id ? 'mus-row--active' : undefined} onClick={() => void open(s.id)}>
                    <td className="num mus-mono">{s.id}</td>
                    <td>{s.title || 'Untitled'}</td>
                    <td className="num mus-mono">{s.bpm ? s.bpm.toFixed(1) : '–'}</td>
                    <td className="mus-mono">{fmt(s.duration_sec)}</td>
                    <td>{[...new Set(s.sections)].filter((k) => k !== 'break').join(', ')}</td>
                    <td className="num mus-mono">{s.breaks}</td>
                    <td>{s.video_id ? `#${s.video_id}` : <span className="mus-muted">file</span>}</td>
                    <td className="num">
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={<X />}
                        label="Delete this analysis"
                        onClick={(e) => {
                          e.stopPropagation()
                          setRemoving(s.id)
                        }}
                      />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {cur && (
        <div ref={detailRef}>
          <SongDetail
            key={cur.id}
            song={cur}
            localUrl={lastFile?.id === cur.id ? lastFile.url : null}
            onChange={setCur}
            onRename={() => setRenaming(true)}
          />
        </div>
      )}

      {renaming && cur && (
        <NameDialog title="Rename song" label="Song title" initial={cur.title || ''} submitLabel="Save" onSubmit={rename} onClose={() => setRenaming(false)} />
      )}
      {removing !== null && (
        <ConfirmDialog
          title="Delete song analysis"
          message="Delete this song analysis? (The video is not affected.)"
          onConfirm={() => remove(removing)}
          onClose={() => setRemoving(null)}
        />
      )}
    </div>
  )
}

// ── Detail: stats, player with beat grid, sections, caveats, timing ─────────

function SongDetail({
  song,
  localUrl,
  onChange,
  onRename,
}: {
  song: Song
  localUrl: string | null
  onChange: (s: Song) => void
  onRename: () => void
}) {
  const res = song.result
  const mediaRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const timeRef = useRef<HTMLSpanElement>(null)
  const countRef = useRef<HTMLSpanElement>(null)
  const songRef = useRef(song)
  const clickRef = useRef(false)
  const actxRef = useRef<AudioContext | null>(null)
  const [playing, setPlaying] = useState(false)
  const [click, setClick] = useState(false)

  useEffect(() => {
    songRef.current = song
  })

  const src = song.video_id ? `/media/video/${song.video_id}` : localUrl

  // Draw loop: time, count, click track and the beat-grid canvas follow the media clock
  useEffect(() => {
    let raf = 0
    let lastBeat = -1
    const loop = () => {
      const media = mediaRef.current
      const s = songRef.current
      const t = media?.currentTime || 0
      const i = beatIndex(s.result.beats, t)
      if (timeRef.current) timeRef.current.textContent = fmt(t)
      const c = i >= 0 ? s.result.counts[i] : null
      const el = countRef.current
      if (el) {
        el.textContent = c ? String(c) : '–'
        el.classList.toggle('mus-count--accent', c === 4 || c === 8)
      }
      if (clickRef.current && media && !media.paused && i >= 0 && i !== lastBeat && c) beep(actxRef.current, c)
      lastBeat = i
      if (canvasRef.current) drawGrid(canvasRef.current, s, t)
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [])

  useEffect(
    () => () => {
      mediaRef.current?.pause()
      void actxRef.current?.close()
    },
    [],
  )

  function togglePlay() {
    const m = mediaRef.current
    if (!m || !src) return
    if (m.paused) void m.play()
    else m.pause()
  }

  function toggleClick() {
    const on = !click
    setClick(on)
    clickRef.current = on
    if (on && !actxRef.current) actxRef.current = newAudioContext()
  }

  function seek(t: number) {
    if (src && mediaRef.current) mediaRef.current.currentTime = t
  }

  async function setOne() {
    const i = beatIndex(res.beats, mediaRef.current?.currentTime || 0)
    if (i < 0) return
    try {
      const u = await patchSong(song.id, { one_beat_index: i })
      onChange({ ...song, count_offset: u.count_offset, result: { ...song.result, counts: u.result.counts } })
    } catch {
      /* unchanged */
    }
  }

  const tiles: [string | number, string][] = [
    [res.bpm.toFixed(1), 'BPM'],
    [res.beats.length, 'Beats'],
    [Math.floor(res.beats.length / 8), '8-counts'],
    [res.breaks.length, 'Breaks'],
    [`${Math.round((res.count_confidence || 0) * 100)}%`, 'Count confidence'],
  ]

  return (
    <Card
      title={song.title || 'Song'}
      actions={
        <div className="mus-row">
          {song.video_id && (
            <Link className="btn btn--secondary btn--sm" to={`/studio?open=${song.video_id}`}>
              Open in Studio
            </Link>
          )}
          <Button size="sm" onClick={onRename}>
            Rename
          </Button>
        </div>
      }
    >
      <div className="mus-stats">
        {tiles.map(([v, l]) => (
          <Stat key={l} label={l} value={v} />
        ))}
      </div>

      <div className="mus-player">
        <div className="mus-player__bar">
          <button type="button" className="mus-pbtn" onClick={togglePlay} disabled={!src}>
            {playing ? <Pause /> : <Play />}
            {playing ? 'Pause' : 'Play'}
          </button>
          <button
            type="button"
            className={`mus-pbtn${click ? ' mus-pbtn--on' : ''}`}
            aria-pressed={click}
            onClick={toggleClick}
            title="Click on every beat (1 high, 4 and 8 accented)"
          >
            Click
          </button>
          <button type="button" className="mus-pbtn" onClick={setOne} title="If the count is off, press while the music is on the real 1">
            This beat is 1
          </button>
          <span className="mus-ptime" ref={timeRef}>
            0:00.00
          </span>
          {!src && <span className="mus-pnote">Analysed from a local file: choose it again to play along.</span>}
          <span className="mus-spacer" />
          <span className="mus-count" ref={countRef}>
            –
          </span>
        </div>
        <canvas
          ref={canvasRef}
          className="mus-grid"
          title="Click to seek"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            seek(((e.clientX - r.left) / r.width) * res.duration_sec)
          }}
        />
        <div className="mus-legend">
          <Swatch kind="derecho" /> Derecho <Swatch kind="majao" /> Majao <Swatch kind="mambo" /> Mambo <Swatch kind="break" /> Break{' '}
          <Swatch kind="intro" /> Intro / outro · orange ticks are count 1
        </div>
        <video
          ref={mediaRef}
          src={src ?? undefined}
          playsInline
          hidden
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
        />
      </div>

      <div className="mus-grid-2">
        <div>
          <h4 className="mus-h4">
            Sections <Badge tone="warning">estimate</Badge>
          </h4>
          <div className="table-wrap">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>Section</th>
                  <th>From</th>
                  <th>To</th>
                </tr>
              </thead>
              <tbody>
                {res.sections.map((s, i) => (
                  <tr key={i} onClick={() => seek(s.start)}>
                    <td>
                      <Swatch kind={s.kind} /> {s.label}
                    </td>
                    <td className="mus-mono">{fmt(s.start)}</td>
                    <td className="mus-mono">{fmt(s.end)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <h4 className="mus-h4">How to read this</h4>
          <ul className="mus-list">
            {(res.caveats || []).map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        </div>
      </div>

      {song.video_id && <TimingBox videoId={song.video_id} />}
    </Card>
  )
}

function Swatch({ kind }: { kind: string }) {
  return <span className="mus-swatch" style={{ background: `var(${SECTION_VARS[kind] ?? '--text-3'})` }} />
}

function beep(actx: AudioContext | null, c: number) {
  if (!actx) return
  if (actx.state === 'suspended') void actx.resume()
  const o = actx.createOscillator()
  const g = actx.createGain()
  o.frequency.value = c === 1 ? 1500 : c === 4 || c === 8 ? 1100 : 800
  g.gain.setValueAtTime(0.25, actx.currentTime)
  g.gain.exponentialRampToValueAtTime(0.001, actx.currentTime + 0.05)
  o.connect(g)
  g.connect(actx.destination)
  o.start()
  o.stop(actx.currentTime + 0.06)
}

/** Sections as bands, the energy curve, beat ticks (count 1 taller, in orange) and the playhead. */
function drawGrid(c: HTMLCanvasElement, song: Song, t: number | null) {
  const dpr = window.devicePixelRatio || 1
  const w = c.clientWidth
  const h = c.clientHeight
  if (!w || !h) return
  if (c.width !== Math.round(w * dpr)) c.width = Math.round(w * dpr)
  if (c.height !== Math.round(h * dpr)) c.height = Math.round(h * dpr)
  const ctx = c.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  const res = song.result
  const dur = res.duration_sec || 1
  const X = (x: number) => (x / dur) * w
  ctx.clearRect(0, 0, w, h)
  res.sections.forEach((s) => {
    ctx.fillStyle = cssVar(SECTION_VARS[s.kind] ?? '--text-3', '#555')
    ctx.globalAlpha = 0.22
    ctx.fillRect(X(s.start), 0, X(s.end) - X(s.start), h)
  })
  ctx.globalAlpha = 1
  const e = res.energy_10hz || []
  ctx.strokeStyle = 'rgba(255,255,255,0.55)'
  ctx.beginPath()
  e.forEach((v, i) => {
    const x = (i / Math.max(1, e.length - 1)) * w
    const y = h - 14 - v * (h - 30)
    if (i) ctx.lineTo(x, y)
    else ctx.moveTo(x, y)
  })
  ctx.stroke()
  const dense = res.beats.length / w > 0.3
  const oneColor = cssVar('--chart-4', '#ff8800')
  res.beats.forEach((b, i) => {
    const one = res.counts[i] === 1
    if (dense && !one) return
    ctx.fillStyle = one ? oneColor : 'rgba(255,255,255,0.3)'
    ctx.fillRect(X(b), one ? h - 14 : h - 8, one ? 2 : 1, one ? 14 : 8)
  })
  if (t != null) {
    ctx.fillStyle = '#fff'
    ctx.fillRect(X(t) - 1, 0, 2, h)
  }
}

