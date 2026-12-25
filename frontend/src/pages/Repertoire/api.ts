// Repertoire API (core/api/repertoire.py): the user's move library, tagged moments in videos,
// spaced-repetition reviews, stats and move suggestions from the movement analysis.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'

// ── Shapes ───────────────────────────────────────────────────────────────────

export type Status = 'learning' | 'comfortable' | 'mastered'
export const STATUSES: Status[] = ['learning', 'comfortable', 'mastered']
export type Rating = 'again' | 'hard' | 'good' | 'easy'
export const RATINGS: Rating[] = ['again', 'hard', 'good', 'easy']

export type Instance = {
  id: number
  video_id: number
  repertoire_move_id: number
  start_sec: number
  end_sec: number | null
  source?: string | null
  confidence?: number | null
  note?: string | null
  studio_url: string
}

export type Move = {
  id: number
  name: string
  move_key: string | null
  family: string
  status: Status
  custom?: boolean
  practice_count?: number | null
  next_review_at?: string | null
  interval_days?: number | null
  due?: boolean
  notes?: string | null
  summary?: string | null
  points?: string[]
  drills?: { title: string }[]
  styles?: string[]
  instances?: Instance[]
}

export type KbMove = {
  key: string
  title: string
  level: string
  family: string
  style?: string[]
  summary?: string | null
  tags?: string[]
}

export type Stats = {
  total: number
  by_status: Partial<Record<Status, number>>
  coverage_by_level: Record<string, { total: number; in_library: number }>
  tagged_moments: number
  streak_days: number
}

export type Due = {
  due: Move[]
  neglected: { id: number; name: string; message: string }[]
  streak_days: number
}

export type PickerVideo = { id: number; title: string | null; has_pose: boolean; url: string | null }

export type Tag = Instance & { move_name: string | null; move_key: string | null }

export type Suggestion = {
  move_key: string
  move_name: string
  start_sec: number
  end_sec: number
  confidence: number
  reason: string
  role?: string | null
}

export type Match = { video_id: number; start_sec: number; end_sec: number; title?: string | null; score?: number | null }

// ── Queries ──────────────────────────────────────────────────────────────────

const KEY = 'repertoire'

export const useMoves = () =>
  useQuery({ queryKey: [KEY, 'moves'], queryFn: async () => (await api<{ moves: Move[] }>('/api/repertoire/moves')).moves })

export const useStats = () => useQuery({ queryKey: [KEY, 'stats'], queryFn: () => api<Stats>('/api/repertoire/stats') })

export const useDue = () => useQuery({ queryKey: [KEY, 'due'], queryFn: () => api<Due>('/api/repertoire/due') })

export const useKbMoves = () =>
  useQuery({
    queryKey: ['knowledge', 'moves'],
    queryFn: async () => (await api<{ moves: KbMove[] }>('/api/knowledge/moves')).moves,
    staleTime: Infinity,
  })

export const useVideos = () =>
  useQuery({
    queryKey: [KEY, 'videos'],
    queryFn: async () => (await api<{ videos: PickerVideo[] }>('/api/studio/library')).videos,
  })

export const useTags = (videoId: number | null) =>
  useQuery({
    queryKey: [KEY, 'tags', videoId],
    queryFn: async () => (await api<{ tags: Tag[] }>(`/api/repertoire/videos/${videoId}/tags`)).tags,
    enabled: videoId !== null,
  })

/** Suggestions are fetched when a video is chosen, not refreshed by other edits (as before). */
export const useSuggestions = (videoId: number | null) =>
  useQuery({
    queryKey: ['repertoire-suggestions', videoId],
    queryFn: () => api<{ suggestions: Suggestion[]; note?: string }>(`/api/repertoire/videos/${videoId}/suggestions`),
    enabled: videoId !== null,
    staleTime: Infinity,
    retry: false,
  })

/** Refetch everything the page shows after a change (library, stats, due list, tags). */
export function useRefresh() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: [KEY] })
}

// ── Mutations ────────────────────────────────────────────────────────────────

export const addMove = (body: { move_key: string } | { name: string; style: string | null }) =>
  api<Move>('/api/repertoire/moves', { method: 'POST', json: body })

export const editMove = (id: number, body: { status?: Status; notes?: string; name?: string }) =>
  api<Move>(`/api/repertoire/moves/${id}`, { method: 'PATCH', json: body })

export const deleteMove = (id: number) => api<{ deleted: number }>(`/api/repertoire/moves/${id}`, { method: 'DELETE' })

export const reviewMove = (id: number, rating: Rating) =>
  api<Move>(`/api/repertoire/moves/${id}/review`, { method: 'POST', json: { rating } })

export type NewInstance = {
  video_id: number
  start_sec: number
  end_sec: number | null
  repertoire_move_id?: number
  move_key?: string
  source?: string
  confidence?: number
}

export const addInstance = (body: NewInstance) =>
  api<Instance & { move: { id: number; name: string; move_key: string | null; added_to_library: boolean } }>(
    '/api/repertoire/instances',
    { method: 'POST', json: body },
  )

export const deleteInstance = (id: number) => api<{ deleted: number }>(`/api/repertoire/instances/${id}`, { method: 'DELETE' })

export const computeFeatures = (videoId: number) => api<unknown>(`/api/videos/${videoId}/compute-features`, { method: 'POST' })

export const findSimilar = (videoId: number, body: { start_sec: number; end_sec: number; person_id: number; top_k: number }) =>
  api<{ matches?: Match[]; results?: Match[] }>(`/api/videos/${videoId}/find-similar`, { method: 'POST', json: body })

// ── Formatting ───────────────────────────────────────────────────────────────

/** m:ss.s, or an en dash for no time. */
export function fmt(t: number | null | undefined) {
  if (t === null || t === undefined || !Number.isFinite(t)) return '–'
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(1)}`
}

export const span = (a: number, b: number | null | undefined) => (b !== null && b !== undefined ? `${fmt(a)}–${fmt(b)}` : fmt(a))

export const nice = (s: string | null | undefined) => String(s ?? '').replace(/_/g, ' ')

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

export const STATUS_TONE: Record<Status, 'warning' | 'accent' | 'success'> = {
  learning: 'warning',
  comfortable: 'accent',
  mastered: 'success',
}

export const videoTitle = (videos: PickerVideo[] | undefined, id: number) =>
  videos?.find((v) => v.id === id)?.title || `Video ${id}`
