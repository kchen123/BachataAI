// Musicality API (core/api/musicality.py, core/api/studio.py, core/api/knowledge.py). Same URLs and
// JSON shapes as the Flask version. Audio decode and upload live in lib/pasoAudio.ts.
import { api } from '../../api/client'

export type SectionKind = 'intro' | 'derecho' | 'majao' | 'mambo' | 'break' | 'outro' | string

export type LibraryVideo = { id: number; title: string | null; has_pose?: boolean }

export type SongSummary = {
  id: number
  video_id: number | null
  source: 'video' | 'file' | string
  title: string | null
  bpm: number | null
  duration_sec: number | null
  count_offset: number | null
  algo_version?: string | null
  created_at?: string | null
  breaks: number
  sections: SectionKind[]
  count_confidence?: number | null
}

export type Section = { kind: SectionKind; label: string; start: number; end: number }

export type SongResult = {
  bpm: number
  duration_sec: number
  beats: number[]
  counts: number[]
  breaks: { start: number; end?: number }[]
  sections: Section[]
  energy_10hz?: number[]
  count_confidence?: number | null
  caveats?: string[]
  one_index?: number
}

export type Song = SongSummary & { result: SongResult; served_from_cache?: boolean }

export type SectionTiming = { median_ms: number; on_beat_ratio: number; steps: number }

export type DancerTiming = {
  dancer: number
  role?: string | null
  available: boolean
  reason?: string
  steps: number
  median_offset_ms: number
  spread_ms: number
  on_beat_ratio: number
  verdict: string
  by_section: Record<string, SectionTiming>
  tap_on_4_8_ratio: number | null
  breaks: { start: number; marked: boolean }[]
  score: number
  events: { type: string; offset_ms: number }[]
}

export type TimingReport = { dancers: DancerTiming[]; caveats: string[]; video_id?: number }

export type KbEntry = { key: string; title: string; summary: string; category: string; points?: string[] }

export const getLibrary = () => api<{ videos: LibraryVideo[] }>('/api/studio/library').then((d) => d.videos ?? [])
export const getSongs = () => api<{ songs: SongSummary[] }>('/api/musicality/songs').then((d) => d.songs ?? [])
export const getSong = (id: number) => api<Song>(`/api/musicality/${id}`)
export const patchSong = (id: number, body: { title?: string; one_beat_index?: number; count_offset?: number }) =>
  api<Song>(`/api/musicality/${id}`, { method: 'PATCH', json: body })
export const deleteSong = (id: number) => api<{ deleted: number }>(`/api/musicality/${id}`, { method: 'DELETE' })
export const getTiming = (videoId: number) => api<TimingReport>(`/api/videos/${videoId}/timing`)
export const getMusicalityConcepts = () =>
  api<{ results: KbEntry[] }>('/api/knowledge/search?category=musicality&limit=40').then((d) => d.results ?? [])

// ── Formatting ───────────────────────────────────────────────────────────────

/** m:ss.ss, or "–" when unknown. */
export function fmt(t: number | null | undefined) {
  if (t == null || !Number.isFinite(t)) return '–'
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(2)}`
}

export const signedMs = (v: number) => `${v > 0 ? '+' : ''}${v}`
export const pct = (v: number) => `${Math.round(v * 100)}%`
export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Section colours: CSS custom properties, resolved for canvas drawing. */
export const SECTION_VARS: Record<string, string> = {
  intro: '--text-3',
  derecho: '--chart-1',
  majao: '--chart-3',
  mambo: '--chart-4',
  break: '--chart-neg',
  outro: '--text-3',
}

export const SECTION_NAMES: Record<string, string> = {
  derecho: 'Derecho',
  majao: 'Majao',
  mambo: 'Mambo',
  intro: 'Intro',
  outro: 'Outro',
  break: 'Break',
}

export function cssVar(name: string, fallback: string) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

/** Index of the beat playing at time t (beats sorted), or -1 before the first beat. */
export function beatIndex(beats: number[], t: number) {
  let lo = 0
  let hi = beats.length - 1
  if (!beats.length || t < beats[0] - 0.08) return -1
  while (lo < hi) {
    const m = (lo + hi + 1) >> 1
    if (beats[m] <= t + 0.04) lo = m
    else hi = m - 1
  }
  return lo
}
