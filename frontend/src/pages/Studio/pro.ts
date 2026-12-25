// Pure helpers for the Studio Pro player (ProPlayer.tsx) and the Compare page.
import type { MusicSection } from './api'

export const SPEEDS = [0.1, 0.25, 0.5, 0.75, 1, 1.25, 1.5]

/** m:ss.cc, or – for a missing time. */
export function fmt(t: number | null | undefined) {
  if (t === null || t === undefined || !isFinite(t)) return '–'
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2)
}

/** Clamp a seek target to [0, duration - margin] (no upper bound while the duration is unknown). */
export function clampTime(t: number, duration: number, margin = 0) {
  const max = duration && isFinite(duration) ? duration - margin : 1e9
  return Math.max(0, Math.min(max, t))
}

/** The next speed in SPEEDS from the current playback rate, one step slower (-1) or faster (+1). */
export function nextSpeed(current: number, dir: number) {
  let i = SPEEDS.findIndex((s) => s >= current - 1e-6)
  if (i < 0) i = SPEEDS.length - 1
  i = Math.max(0, Math.min(SPEEDS.length - 1, i + dir))
  return SPEEDS[i]
}

const COMMON_FPS = [23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 120, 240]

/** The common frame rate nearest the median of the measured samples (30 without samples). */
export function nearestFps(samples: number[]) {
  if (!samples.length) return 30
  const s = samples.slice().sort((x, y) => x - y)
  const med = s[s.length >> 1]
  return COMMON_FPS.reduce((b, c) => (Math.abs(c - med) < Math.abs(b - med) ? c : b), 30)
}

/** Index of the beat playing at time t (40 ms early tolerance), or -1 before the first beat. */
export function beatIndexAt(beats: number[], t: number) {
  if (!beats.length || t < beats[0] - 0.08) return -1
  let lo = 0
  let hi = beats.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (beats[mid] <= t + 0.04) lo = mid
    else hi = mid - 1
  }
  return lo
}

export function sectionAt(sections: MusicSection[] | undefined, t: number) {
  return (sections || []).find((x) => t >= x.start && t < x.end) ?? null
}

/** Time of the first count 1 in a beat grid (to align two songs), or null. */
export function firstOne(m: { beats?: number[]; counts?: number[] } | null | undefined) {
  if (!m || !m.beats || !m.counts) return null
  const i = m.counts.indexOf(1)
  return i >= 0 ? (m.beats[i] ?? null) : null
}

/** Keyboard shortcuts shown by the ? help overlay. */
export const HELP: [string, string][] = [
  ['Space', 'play / pause'], ['← →  , .', 'one frame back / forward'], ['Shift + ← →', 'one second'],
  ['- =', 'slower / faster'], ['[ ]', 'set A / B (B starts the loop)'], ['L', 'loop on / off'],
  ['M', 'mirror'], ['T', 'tag a move (Repertoire)'], ['C', 'count overlay'], ['K', 'metronome click'], ['N', 'note at this moment'],
  ['Home', 'jump to A (or start)'], ['?', 'this help'],
]
