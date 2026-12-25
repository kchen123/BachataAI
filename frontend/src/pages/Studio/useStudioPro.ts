// Studio Pro player: frame stepping, slow motion, A–B loop, mirror, keyboard shortcuts, timeline
// markers and notes, the 1–8 count overlay and metronome click from Musicality, move tagging,
// Ask Coach and Compare. Port of core/static/js/studio_player.js.
//
// useStudioPro() holds the state; ProPlayer.tsx has the components: <ProStageOverlays> inside the
// video stage (count, help, toast) and <ProControls> under it (bar, timeline, marker list). Other
// features can add buttons to the bar with `actions` (the Flask StudioPlayer.registerAction hook).
import { useCallback, useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { analyseVideo } from '../../lib/pasoAudio'
import {
  addMarker as apiAddMarker, deleteMarker as apiDeleteMarker, editMarker as apiEditMarker, getMoves, getMusicGrid, listMarkers, tagMove,
  type Marker, type MarkerBody, type MoveOption, type MusicGrid, type Video,
} from './api'
import { beatIndexAt, clampTime, fmt, nearestFps, nextSpeed, sectionAt } from './pro'

export type ProContext = {
  videoId: number
  t: number
  range: { a: number; b: number } | null
  player: HTMLVideoElement | null
  toast: (msg: string) => void
}

/** A button another feature adds to the bar (StudioPlayer.registerAction in Flask). */
export type ProAction = { id: string; label: string; title?: string; run: (ctx: ProContext) => void }

/** Deep link from other pages: /studio?open=<id>&t=<s>[&a=<s>&b=<s>]. */
export type ProInitial = { t?: number; a?: number; b?: number }

type MusicStatus = { kind: 'none' } | { kind: 'bpm'; bpm: number } | { kind: 'analyse' } | { kind: 'msg'; text: string }

let moveCache: MoveOption[] | null = null

const SECTION_COLOURS: Record<string, string> = {
  intro: '#6b7280', derecho: '#3b82f6', majao: '#8b5cf6', mambo: '#ff8800', break: '#e04040', outro: '#6b7280',
}


const token = (el: Element, name: string, fallback: string) => getComputedStyle(el).getPropertyValue(name).trim() || fallback

export function useStudioPro({
  video,
  videoRef,
  stageRef,
  initial,
}: {
  video: Video
  videoRef: RefObject<HTMLVideoElement | null>
  stageRef: RefObject<HTMLElement | null>
  initial?: ProInitial
}) {
  const navigate = useNavigate()
  const videoId = video.id
  const [speed, setSpeedState] = useState(1)
  const [a, setAState] = useState<number | null>(null)
  const [b, setBState] = useState<number | null>(null)
  const [loop, setLoop] = useState(false)
  const [mirror, setMirror] = useState(false)
  const [counts, setCounts] = useState(true)
  const [click, setClick] = useState(false)
  const [paused, setPaused] = useState(true)
  const [markers, setMarkers] = useState<Marker[]>([])
  const [music, setMusic] = useState<MusicGrid | null>(null)
  const [musicStatus, setMusicStatus] = useState<MusicStatus>({ kind: 'none' })
  const [help, setHelp] = useState(false)
  const [toastMsg, setToastMsg] = useState<string | null>(null)
  const [note, setNote] = useState<{ t: number; text: string } | null>(null)
  const [tagging, setTagging] = useState<{ moves: MoveOption[]; key: string } | null>(null)
  const [editing, setEditing] = useState<Marker | null>(null)
  const [beat, setBeat] = useState<{ count: number; section: string | null } | null>(null)

  const timelineRef = useRef<HTMLCanvasElement>(null)
  const timeRef = useRef<HTMLSpanElement>(null)
  const noteRef = useRef<HTMLInputElement>(null)
  const fps = useRef(30)
  const audioCtx = useRef<AudioContext | null>(null)
  const toastTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // The animation loop reads the latest state from here
  const live = useRef({ a, b, loop, markers, music, counts, click })
  useEffect(() => {
    live.current = { a, b, loop, markers, music, counts, click }
  })

  const player = () => videoRef.current

  const toast = useCallback((msg: string) => {
    setToastMsg(msg)
    clearTimeout(toastTimer.current)
    toastTimer.current = setTimeout(() => setToastMsg(null), 1600)
  }, [])
  useEffect(() => () => clearTimeout(toastTimer.current), [])

  // ── Playback ──────────────────────────────────────────────────────────────
  const togglePlay = () => {
    const p = player()
    if (!p) return
    if (p.paused) p.play().catch(() => {})
    else p.pause()
  }
  const step = (frames: number) => {
    const p = player()
    if (!p) return
    p.pause()
    p.currentTime = clampTime(p.currentTime + frames / (fps.current || 30), p.duration, 0.001)
  }
  const seekBy = (s: number) => {
    const p = player()
    if (p) p.currentTime = clampTime(p.currentTime + s, p.duration)
  }
  const setSpeed = (s: number) => {
    const p = player()
    if (p) p.playbackRate = s
    setSpeedState(s)
    toast(s + '×')
  }
  const nudgeSpeed = (dir: number) => setSpeed(nextSpeed(player()?.playbackRate ?? 1, dir))

  const setRange = useCallback((ra: number | null, rb: number | null) => {
    setAState(ra)
    setBState(rb)
    setLoop(rb !== null)
  }, [])
  const setA = () => {
    const t = player()?.currentTime ?? 0
    setAState(t)
    if (b !== null && b <= t) setBState(null)
    toast('A ' + fmt(t))
  }
  const setB = () => {
    const t = player()?.currentTime ?? 0
    if (a === null || t <= a) return toast('Set A before B')
    setBState(t)
    setLoop(true)
    toast('Loop ' + fmt(a) + ' → ' + fmt(t))
  }
  const toggleLoop = () => {
    if (a === null || b === null) return toast('Set A and B first ([ and ])')
    setLoop((l) => !l)
  }
  const clearRange = () => setRange(null, null)
  const toggleMirror = () => {
    const on = !mirror
    setMirror(on)
    toast(on ? 'Mirrored (learn facing the screen)' : 'Mirror off')
  }
  const toggleCounts = () => {
    const on = !counts
    setCounts(on)
    if (on && !music) toast('No Musicality analysis yet. Open Musicality to analyse this song.')
  }
  const toggleClick = () => {
    if (!music) return toast('Metronome needs the beat grid. Analyse the song in Musicality first.')
    let on = !click
    if (on && !audioCtx.current) {
      try {
        const w = window as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext }
        const AC = w.AudioContext || w.webkitAudioContext
        audioCtx.current = AC ? new AC() : null
        if (!audioCtx.current) on = false
      } catch {
        on = false
      }
    }
    setClick(on)
  }
  const playClick = (count: number) => {
    const ctx = audioCtx.current
    if (!ctx) return
    if (ctx.state === 'suspended') void ctx.resume()
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.frequency.value = count === 1 ? 1500 : count === 4 || count === 8 ? 1100 : 800
    g.gain.setValueAtTime(0.25, ctx.currentTime)
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.05)
    o.connect(g)
    g.connect(ctx.destination)
    o.start()
    o.stop(ctx.currentTime + 0.06)
  }
  useEffect(
    () => () => {
      void audioCtx.current?.close().catch(() => {})
    },
    [],
  )

  // ── Repertoire tagging, Coach, Compare ────────────────────────────────────
  const startTag = async () => {
    player()?.pause()
    if (!moveCache) {
      try {
        moveCache = (await getMoves()).moves ?? []
      } catch {
        moveCache = []
      }
    }
    if (!moveCache.length) return toast('Move list unavailable')
    const list = moveCache
    setTagging((cur) => cur ?? { moves: list, key: list[0].key })
    toast(a !== null && b !== null ? 'Tagging ' + fmt(a) + '–' + fmt(b) : 'Tagging this moment (set A–B for a range)')
  }
  const saveTag = async () => {
    if (!tagging) return
    const range = a !== null && b !== null
    const body = { video_id: videoId, move_key: tagging.key, start_sec: range ? a : (player()?.currentTime ?? 0), end_sec: range ? b : null }
    setTagging(null)
    try {
      const d = await tagMove(body)
      toast('Tagged in My Repertoire' + (d?.move?.added_to_library ? ' (added to your library)' : ''))
    } catch (err) {
      toast((err as Error).message || 'Could not tag the move')
    }
  }
  const askCoach = () => navigate(`/learn/coach?video=${videoId}&t=${(player()?.currentTime ?? 0).toFixed(2)}`)
  const openCompare = () => navigate(`/studio/compare?a=${videoId}`)
  const toggleHelp = () => setHelp((h) => !h)

  // ── Markers ───────────────────────────────────────────────────────────────
  useEffect(() => {
    let alive = true
    listMarkers(videoId)
      .then((r) => alive && setMarkers(r.markers ?? []))
      .catch(() => alive && setMarkers([]))
    return () => {
      alive = false
    }
  }, [videoId])

  const startNote = () => {
    const p = player()
    p?.pause()
    setNote({ t: p?.currentTime ?? 0, text: '' })
    requestAnimationFrame(() => noteRef.current?.focus())
  }

  const addMarker = useCallback(
    async (body: MarkerBody) => {
      try {
        const m = await apiAddMarker(videoId, body)
        setMarkers((ms) => [...ms, m].sort((x, y) => x.t_sec - y.t_sec))
        toast('Saved')
        return m
      } catch (err) {
        toast((err as Error).message || 'Could not save the note')
        return null
      }
    },
    [videoId, toast],
  )
  const onNoteKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    e.stopPropagation()
    if (!note) return
    if (e.key === 'Escape') {
      e.preventDefault()
      setNote(null)
      return
    }
    if (e.key !== 'Enter') return
    const text = note.text.trim()
    const t = note.t
    setNote(null)
    if (!text) return
    const body: MarkerBody = { t_sec: t, label: text.slice(0, 120), note: text.length > 120 ? text : null, kind: 'note' }
    if (a !== null && b !== null && t >= a && t <= b) {
      body.t_sec = a
      body.t_end_sec = b
      body.kind = 'loop'
    }
    void addMarker(body)
  }
  const removeMarker = async (id: number) => {
    try {
      await apiDeleteMarker(id)
      setMarkers((ms) => ms.filter((m) => m.id !== id))
    } catch {
      /* left in place, as before */
    }
  }
  const saveEdit = async (m: Marker, text: string) => {
    const updated = await apiEditMarker(m.id, { label: text.slice(0, 120), note: text.length > 120 ? text : null })
    setMarkers((ms) => ms.map((x) => (x.id === m.id ? { ...x, ...updated } : x)))
  }
  const openMarker = (m: Marker) => {
    if (m.t_end_sec !== null && m.t_end_sec !== undefined) {
      setAState(m.t_sec)
      setBState(m.t_end_sec)
      setLoop(true)
    }
    const p = player()
    if (p) p.currentTime = m.t_sec
  }

  // ── Musicality (beats, counts, sections) ──────────────────────────────────
  const loadMusic = useCallback(async (reset = false) => {
    if (reset) {
      setMusic(null)
      setMusicStatus({ kind: 'none' })
    }
    try {
      const m = await getMusicGrid(videoId)
      if (m && m.beats && m.beats.length) {
        setMusic(m)
        setMusicStatus({ kind: 'bpm', bpm: m.bpm })
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setMusicStatus({ kind: 'analyse' })
    }
  }, [videoId])
  useEffect(() => {
    let alive = true
    getMusicGrid(videoId)
      .then((m) => {
        if (alive && m && m.beats && m.beats.length) {
          setMusic(m)
          setMusicStatus({ kind: 'bpm', bpm: m.bpm })
        }
      })
      .catch((err) => {
        if (alive && err instanceof ApiError && err.status === 404) setMusicStatus({ kind: 'analyse' })
      })
    return () => {
      alive = false
    }
  }, [videoId])
  const analyseSong = async () => {
    try {
      await analyseVideo(videoId, undefined, (msg) => setMusicStatus({ kind: 'msg', text: msg }))
      setCounts(true)
      await loadMusic(true)
    } catch (err) {
      setMusicStatus({ kind: 'msg', text: (err as Error).message })
    }
  }

  // ── Set up the element: speed 1, fps measurement, deep-link range and time, play state ──
  useEffect(() => {
    const p = videoRef.current
    if (!p) return
    p.playbackRate = 1
    const onPlay = () => setPaused(false)
    const onPause = () => setPaused(true)
    p.addEventListener('play', onPlay)
    p.addEventListener('pause', onPause)

    // Frame rate from presented frames (snapped to a common rate), else 30
    let samples: number[] = []
    let last: VideoFrameCallbackMetadata | null = null
    let handle = 0
    let done = false
    const cb: VideoFrameRequestCallback = (_now, meta) => {
      if (done) return
      if (last && meta.mediaTime > last.mediaTime && meta.presentedFrames - last.presentedFrames === 1) {
        const dt = meta.mediaTime - last.mediaTime
        if (dt > 0.004 && dt < 0.2) samples.push(1 / dt)
      }
      last = meta
      if (samples.length < 40) handle = p.requestVideoFrameCallback(cb)
      else {
        fps.current = nearestFps(samples)
        samples = []
      }
    }
    if ('requestVideoFrameCallback' in p) handle = p.requestVideoFrameCallback(cb)

    const applyInitial = () => {
      if (!initial) return
      const { t, a: ia, b: ib } = initial
      if (ia !== undefined && ib !== undefined && isFinite(ia) && isFinite(ib)) setRange(ia, ib)
      if (t !== undefined && isFinite(t)) p.currentTime = t
      else if (ia !== undefined && isFinite(ia)) p.currentTime = ia
    }
    if (p.readyState >= 1) applyInitial()
    else p.addEventListener('loadedmetadata', applyInitial, { once: true })

    return () => {
      done = true
      if (handle && 'cancelVideoFrameCallback' in p) p.cancelVideoFrameCallback(handle)
      p.removeEventListener('play', onPlay)
      p.removeEventListener('pause', onPause)
      p.removeEventListener('loadedmetadata', applyInitial)
    }
    // initial is read once, when the player opens
  }, [videoRef, setRange]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── Frame loop: A–B loop, time, count overlay, click, timeline ────────────
  useEffect(() => {
    let raf = 0
    let lastBeat = -1
    let beatKey = ''
    const tick = () => {
      const p = videoRef.current
      if (p) {
        const s = live.current
        if (s.loop && s.a !== null && s.b !== null && p.currentTime >= s.b) p.currentTime = s.a
        if (timeRef.current) timeRef.current.textContent = fmt(p.currentTime) + '  f' + Math.round(p.currentTime * fps.current)

        // Count overlay and metronome click
        let next: { count: number; section: string | null } | null = null
        if (s.music) {
          const i = beatIndexAt(s.music.beats, p.currentTime)
          if (i >= 0) {
            const c = s.music.counts[i]
            if (s.counts) next = { count: c, section: sectionAt(s.music.sections, p.currentTime)?.label ?? null }
            if (s.click && !p.paused && i !== lastBeat) playClick(c)
          }
          lastBeat = i
        }
        const key = next ? `${next.count}|${next.section}` : ''
        if (key !== beatKey) {
          beatKey = key
          setBeat(next)
        }
        drawTimeline(p)
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [videoRef]) // eslint-disable-line react-hooks/exhaustive-deps

  function drawTimeline(p: HTMLVideoElement) {
    const c = timelineRef.current
    if (!c) return
    const s = live.current
    const dpr = window.devicePixelRatio || 1
    const w = c.clientWidth || 600
    const h = c.clientHeight || 34
    if (c.width !== Math.round(w * dpr)) c.width = Math.round(w * dpr)
    if (c.height !== Math.round(h * dpr)) c.height = Math.round(h * dpr)
    const ctx = c.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    const dur = p.duration
    if (!dur || !isFinite(dur)) return
    const X = (t: number) => (t / dur) * w
    const accent = token(c, '--accent', '#ff8800')
    const text = token(c, '--text', '#fff')
    if (s.music) {
      for (const sec of s.music.sections ?? []) {
        ctx.fillStyle = SECTION_COLOURS[sec.kind ?? ''] || '#555'
        ctx.globalAlpha = 0.28
        ctx.fillRect(X(sec.start), 0, Math.max(1, X(sec.end) - X(sec.start)), 8)
      }
      ctx.globalAlpha = 1
      const { beats, counts: cs } = s.music
      const dense = beats.length / w > 0.25
      for (let i = 0; i < beats.length; i++) {
        const one = cs[i] === 1
        if (dense && !one) continue
        ctx.fillStyle = one ? accent : text
        ctx.globalAlpha = one ? 0.9 : 0.22
        ctx.fillRect(X(beats[i]), one ? 8 : 14, 1, one ? 14 : 6)
      }
      ctx.globalAlpha = 1
    }
    if (s.a !== null) {
      const end = s.b !== null ? s.b : s.a
      ctx.fillStyle = s.loop ? accent : text
      ctx.globalAlpha = s.loop ? 0.25 : 0.12
      ctx.fillRect(X(s.a), 0, Math.max(2, X(end) - X(s.a)), h)
      ctx.globalAlpha = 1
    }
    for (const m of s.markers) {
      ctx.fillStyle =
        m.kind === 'mistake' ? token(c, '--danger', '#e04040') : m.kind === 'highlight' ? token(c, '--success', '#00aa46') : token(c, '--tone-blue', '#6ab0f6')
      if (m.t_end_sec !== null && m.t_end_sec !== undefined) {
        ctx.globalAlpha = 0.35
        ctx.fillRect(X(m.t_sec), h - 9, X(m.t_end_sec) - X(m.t_sec), 5)
        ctx.globalAlpha = 1
      }
      ctx.beginPath()
      ctx.moveTo(X(m.t_sec) - 4, h)
      ctx.lineTo(X(m.t_sec) + 4, h)
      ctx.lineTo(X(m.t_sec), h - 8)
      ctx.fill()
    }
    ctx.fillStyle = text
    ctx.fillRect(X(p.currentTime) - 1, 0, 2, h)
  }

  const seekTimeline = (clientX: number) => {
    const p = player()
    const c = timelineRef.current
    if (!p || !c || !p.duration) return
    const r = c.getBoundingClientRect()
    p.currentTime = Math.max(0, Math.min(p.duration, ((clientX - r.left) / r.width) * p.duration))
  }

  // ── Keyboard (only while this player is the top dialog) ──────────────────
  const keyHandler = useRef<(e: KeyboardEvent) => void>(() => {})
  const onKeyNow = (e: KeyboardEvent) => {
    const stage = stageRef.current
    if (!stage || !player()) return
    const backdrops = document.querySelectorAll('.modal-backdrop')
    const top = backdrops[backdrops.length - 1]
    if (top && !top.contains(stage)) return
    const target = e.target as HTMLElement | null
    const tag = (target?.tagName || '').toLowerCase()
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable) return
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const map: Record<string, () => void> = {
      ' ': togglePlay,
      ArrowLeft: () => (e.shiftKey ? seekBy(-1) : step(-1)),
      ArrowRight: () => (e.shiftKey ? seekBy(1) : step(1)),
      ',': () => step(-1),
      '.': () => step(1),
      '-': () => nudgeSpeed(-1),
      '=': () => nudgeSpeed(1),
      '+': () => nudgeSpeed(1),
      '[': setA,
      ']': setB,
      l: toggleLoop,
      L: toggleLoop,
      m: toggleMirror,
      M: toggleMirror,
      c: toggleCounts,
      C: toggleCounts,
      k: toggleClick,
      K: toggleClick,
      n: startNote,
      N: startNote,
      t: () => void startTag(),
      T: () => void startTag(),
      '?': toggleHelp,
      Home: () => {
        const p = player()
        if (p) p.currentTime = a !== null ? a : 0
      },
    }
    const fn = map[e.key]
    if (!fn) return
    e.preventDefault()
    e.stopPropagation()
    fn()
  }
  useEffect(() => {
    keyHandler.current = onKeyNow
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keyHandler.current(e)
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [])

  const context = (): ProContext => {
    const p = player()
    return { videoId, t: p ? p.currentTime : 0, player: p, range: a !== null && b !== null ? { a, b } : null, toast }
  }

  return {
    videoId,
    speed, setSpeed, a, b, loop, mirror, counts, click, paused, markers, music, musicStatus, help, toastMsg, note, tagging, editing, beat,
    timelineRef, timeRef, noteRef,
    togglePlay, step, setA, setB, toggleLoop, clearRange, toggleMirror, toggleCounts, toggleClick, startNote, startTag, saveTag,
    askCoach, openCompare, toggleHelp, setNote, onNoteKey, setTagging, setEditing, saveEdit, removeMarker, openMarker, seekTimeline,
    analyseSong, addMarker, setRange, context, reloadMusic: () => loadMusic(true),
  }
}

export type StudioPro = ReturnType<typeof useStudioPro>

