// Coach API (core/api/coach.py, core/api/knowledge.py, core/api/studio.py). Same URLs and JSON shapes
// as the Flask version.
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'

export type CoachStatus = {
  provider?: string
  available: boolean
  reason?: string | null
  models?: Record<string, string>
}

export type LibraryVideo = { id: number; title: string | null; has_pose?: boolean }

export type Drill = { key: string; title: string; duration_min?: number | null; summary: string }

export type Correction = {
  title: string
  skill_label: string
  reliability: string
  evidence: string
  why: string
  advice?: string | null
  drill?: Drill | null
  remeasure: string
}

export type DancerReport = {
  dancer: number
  role?: string | null
  overall: number | null
  summary: string
  strengths: { label: string; score: number; evidence: string }[]
  corrections: Correction[]
  caveats: string[]
}

export type CoachReport = {
  available: boolean
  message?: string
  narrative?: { text: string; provider?: string; model: string; cost_usd: number; tokens_in?: number; tokens_out?: number }
  narrative_error?: string
  music?: unknown
  dancers: DancerReport[]
  plan: { day: number | string; focus: string; items: string[] }[]
  caveats: string[]
  served_from_cache?: boolean
}

export type Thread = { id: number; title: string; video_id: number | null }

export type Grounding = {
  facts?: { path: string }[]
  bundle?: boolean
  moment?: { t_sec: number } | null
  kb?: string[]
  intent?: string
  video_id?: number | null
}

export type Message = {
  id?: number
  role: 'user' | 'assistant' | string
  content: string
  provider?: string | null
  model?: string | null
  cost_usd?: number | null
  tokens_in?: number | null
  tokens_out?: number | null
  grounding?: Grounding | null
}

export type Usage = {
  calls: number
  tokens_in: number
  tokens_out: number
  cached_tokens: number
  cost_usd: number
  by_feature: Record<string, { calls: number; cost_usd: number }>
}

export type KbSummary = { key: string; title: string; category: string; summary: string }

export type KbEntry = KbSummary & {
  level?: string | null
  points?: string[]
  style?: string[]
  roles?: string[]
  skills?: string[]
  measure?: { metric?: string; skill?: string; target?: string | number | null } | null
}

export const KB_CATEGORIES = ['move', 'technique', 'error', 'drill', 'musicality', 'style', 'term'] as const

// ── Queries ──────────────────────────────────────────────────────────────────

export const threadsKey = ['coach', 'threads'] as const

export const useStatus = () =>
  useQuery({
    queryKey: ['coach', 'status'],
    queryFn: () => api<CoachStatus>('/api/coach/status').catch((): CoachStatus => ({ available: false })),
  })

export const useUsage = () => useQuery({ queryKey: ['coach', 'usage'], queryFn: () => api<Usage>('/api/coach/usage'), retry: false })

export const useLibrary = () =>
  useQuery({
    queryKey: ['coach', 'library'],
    queryFn: () => api<{ videos: LibraryVideo[] }>('/api/studio/library').then((d) => d.videos ?? []),
  })

export const useThreads = () =>
  useQuery({
    queryKey: threadsKey,
    queryFn: () => api<{ threads: Thread[] }>('/api/coach/threads').then((d) => d.threads ?? []),
  })

// ── Calls ────────────────────────────────────────────────────────────────────

export const buildReport = (videoId: number | string, refresh?: boolean) =>
  api<CoachReport>(`/api/coach/report/${videoId}${refresh ? '?refresh=1' : ''}`, { method: 'POST' })

export const createThread = (videoId: number | null) =>
  api<Thread>('/api/coach/threads', { method: 'POST', json: videoId ? { video_id: videoId } : {} })

export const getThread = (id: number) => api<{ thread: Thread; messages: Message[] }>(`/api/coach/threads/${id}`)

export const deleteThread = (id: number) => api<{ deleted: number }>(`/api/coach/threads/${id}`, { method: 'DELETE' })

export const askCoach = (id: number, content: string, tSec?: number) =>
  api<{ question: Message; answer: Message }>(`/api/coach/threads/${id}/messages`, {
    method: 'POST',
    json: tSec === undefined ? { content } : { content, t_sec: tSec },
  })

export const searchKb = (q: string, category: string) =>
  api<{ results?: KbSummary[]; entries?: KbSummary[] }>(
    `/api/knowledge/search?limit=40&q=${encodeURIComponent(q)}${category ? `&category=${encodeURIComponent(category)}` : ''}`,
  )
    .then((d) => d.results || d.entries || [])
    .catch((): KbSummary[] => [])

export const getKbEntry = (key: string) =>
  api<{ entry: KbEntry; related?: KbSummary[] }>(`/api/knowledge/entry/${encodeURIComponent(key)}`)

// ── Helpers ──────────────────────────────────────────────────────────────────

export const studioUrl = (vid: number | string, t?: number | null) => `/studio?open=${vid}${t != null ? `&t=${t}` : ''}`
export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))
export const usd = (v: number | string | null | undefined) => `$${(+(v ?? 0)).toFixed(4)}`
