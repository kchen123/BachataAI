// Arena API (core/api/arena.py): Jack & Jill practice sessions and rounds, the practice rubric,
// consistency across rounds and week-by-week competition plans.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'

// ── Shapes ───────────────────────────────────────────────────────────────────

export type Kind = 'jnj_practice' | 'competition'
export type Mode = 'auto' | 'songs' | 'rhythm'

export type SessionItem = {
  id: number
  kind: Kind
  title: string
  role?: string | null
  level?: string | null
  settings?: { mode?: Mode; focus_skills?: string[]; plan_done?: number[] } | null
  competition_name?: string | null
  competition_date?: string | null
  /** Number of rounds (list view). */
  runs: number
  scored_runs: number
}

export type Song = {
  type?: 'song' | 'rhythm'
  title?: string
  bpm?: number | null
  note?: string | null
  playable?: boolean
  video_id?: number | null
  analysis_id?: number | null
  breaks?: number[]
}

export type Challenge = {
  key?: string
  text?: string
  role?: string
  stage?: string
  time_limit_sec?: number
}

export type Criterion = { label: string; score: number | null; source: string; formula: string }

export type Rubric = {
  total: number | null
  confidence: string
  measured_criteria: number
  criteria: Record<string, Criterion>
  challenge?: { status?: string; evidence?: string }
  quality_flags?: string[]
  note?: string
}

export type SelfScores = Partial<Record<CritKey, number>> & { challenge_done?: boolean }

export type Run = {
  id: number
  round_no: number
  song: Song | null
  challenge: Challenge | null
  video_id: number | null
  self_scores: SelfScores | null
  notes: string | null
  rubric: Rubric | null
  total_score: number | null
}

export type SessionDetail = Omit<SessionItem, 'runs'> & { runs: Run[] }

export type Summary = {
  runs: number
  criteria: Record<string, { label: string; mean: number | null; sd: number | null; n: number }>
  most_consistent?: string | null
  least_consistent?: string | null
  total: { mean: number | null; sd: number | null; series: number[] }
  round_nos: number[]
  note?: string
}

export type Week = {
  index: number
  done: boolean
  start: string
  end: string
  title: string
  goal: string
  practice_minutes: number
  drills: { title: string; summary?: string }[]
}

export type Plan = {
  error?: string
  competition_name?: string | null
  days_left: number
  focus_skills: string[]
  progress: number
  weeks: Week[]
  note?: string
}

/** The open practice session and round; runId null means "the latest round". */
export type Selection = { sessionId: number; runId: number | null } | null

export type PickerVideo = { id: number; title: string | null; has_pose: boolean }

export const CRIT = [
  ['timing', 'Timing'],
  ['musicality', 'Musicality'],
  ['technique', 'Technique'],
  ['connection', 'Connection'],
  ['variety', 'Showmanship'],
] as const
export type CritKey = (typeof CRIT)[number][0]

type Tone = 'success' | 'accent' | 'warning' | 'danger' | undefined
export const SRC_TONE: Record<string, Tone> = { measured: 'success', mixed: 'accent', partial: 'warning', self: 'warning', missing: 'danger' }
export const CHALLENGE: Record<string, [Tone, string]> = {
  passed: ['success', 'Challenge passed'],
  missed: ['danger', 'Challenge missed'],
  self_check: ['warning', 'Tick it yourself'],
  not_measurable: [undefined, 'Not measurable'],
}

// ── Queries ──────────────────────────────────────────────────────────────────

const KEY = 'arena'

export const useSessions = () =>
  useQuery({ queryKey: [KEY, 'sessions'], queryFn: async () => (await api<{ sessions: SessionItem[] }>('/api/arena/sessions')).sessions })

export const useSession = (id: number | null) =>
  useQuery({ queryKey: [KEY, 'session', id], queryFn: () => api<SessionDetail>(`/api/arena/sessions/${id}`), enabled: id !== null })

export const useSummary = (id: number | null) =>
  useQuery({ queryKey: [KEY, 'summary', id], queryFn: () => api<Summary>(`/api/arena/sessions/${id}/summary`), enabled: id !== null })

/** A plan for a non-competition session comes back as 400 {error}; shown in place of the plan. */
export const usePlan = (id: number | null) =>
  useQuery({ queryKey: [KEY, 'plan', id], queryFn: () => api<Plan>(`/api/arena/sessions/${id}/plan`), enabled: id !== null, retry: false })

export const useVideos = () =>
  useQuery({
    queryKey: [KEY, 'videos'],
    queryFn: async () => {
      try {
        return (await api<{ videos: PickerVideo[] }>('/api/studio/library')).videos ?? []
      } catch {
        return [] as PickerVideo[]
      }
    },
  })

export function useRefresh() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: [KEY] })
}

// ── Mutations ────────────────────────────────────────────────────────────────

export type NewSession =
  | { kind: 'jnj_practice'; title: string; role: string; settings: { mode: string } }
  | { kind: 'competition'; competition_name: string; title: string; competition_date: string; level: string; role: string }

export const createSession = (body: NewSession) => api<SessionItem>('/api/arena/sessions', { method: 'POST', json: body })

export const deleteSession = (id: number) => api<{ deleted: number }>(`/api/arena/sessions/${id}`, { method: 'DELETE' })

export const patchSession = (id: number, body: { plan_done?: number[]; refresh_focus?: boolean; title?: string; status?: string }) =>
  api<SessionItem>(`/api/arena/sessions/${id}`, { method: 'PATCH', json: body })

export const drawRound = (id: number) => api<Run>(`/api/arena/sessions/${id}/rounds`, { method: 'POST', json: {} })

export const patchRun = (id: number, body: { video_id: string | null; self_scores: SelfScores; notes: string }) =>
  api<Run>(`/api/arena/runs/${id}`, { method: 'PATCH', json: body })

export const scoreRun = (id: number) => api<Run>(`/api/arena/runs/${id}/score`, { method: 'POST', json: {} })

/** Beat grid of an analysed song (Musicality). */
export const musicalityResult = (analysisId: number) =>
  api<{ result?: { beats?: number[]; counts?: (number | string)[] } | null }>(`/api/musicality/${analysisId}`)

// ── Formatting ───────────────────────────────────────────────────────────────

export const mmss = (sec: number) => {
  const s = Math.max(0, Math.round(sec))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

export const dash = (v: number | string | null | undefined) => (v !== null && v !== undefined ? v : '–')
