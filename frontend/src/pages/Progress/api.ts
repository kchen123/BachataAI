// Data access for My Progress. Routes: core/api/progress.py (Flask) / backend/routers/progress.py.
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'

/** Skill keys and labels, in the order of core/insights/profile.SKILL_LABELS. */
export const SKILL_LABELS: [string, string][] = [
  ['timing', 'Timing'], ['consistency', 'Consistency'], ['musicality', 'Musicality'], ['footwork', 'Footwork'],
  ['posture', 'Posture'], ['smoothness', 'Smoothness'], ['body_movement', 'Body movement'], ['turns', 'Turns'],
  ['partnering', 'Partnering'], ['variety', 'Variety'],
]

export type Role = '' | 'lead' | 'follow'
export type Direction = 'up' | 'down' | 'steady'

export type Trend = {
  n: number
  first: number | null
  latest: number | null
  best: number | null
  per_30_days: number | null
  direction: Direction | null
}

export type SeriesPoint = { date: string; score: number; video_id?: number }

export type SkillRow = { key: string; label: string; trend: Trend; series: SeriesPoint[] }

export type SkillScore = {
  available: boolean
  score: number | null
  value: number | string | (number | string)[] | null
  unit: string | null
  basis: string
  reliability?: string
}

export type Profile = { overall: number | null; skills: Record<string, SkillScore>; note: string; role?: string | null }

export type Goal = {
  id: number
  skill_key: string
  skill_label: string
  target: number
  deadline: string | null
  note: string | null
  status: string
  computed_status: 'active' | 'achieved' | 'overdue' | 'dropped' | string
  latest: number | null
  baseline: number | null
  progress_pct: number | null
  days_left: number | null
}

export type PracticeStats = {
  streak_days: number
  this_week_minutes: number
  days_practised: number
  total_minutes: number
  heatmap: { date: string; minutes: number }[]
}

export type Overview = {
  skills: SkillRow[]
  latest: { video_id: number; title: string | null; date: string | null; dancer: number; profile: Profile } | null
  videos_tracked: number
  practice: PracticeStats
  goals: Goal[]
  note: string
}

export type PracticeSession = {
  id: number
  practiced_on: string
  minutes: number
  focus: string | null
  notes: string | null
  video_id: number | null
}

export type TrackedVideo = {
  video_id: number
  title: string | null
  date: string | null
  dancer: number
  dancers: number
  music_used: boolean
  overall: number | null
}

export type SyncResult = {
  videos_with_pose: number
  captured: unknown[]
  up_to_date: number
  failed: unknown[]
  remaining: number
}

export type LibraryVideo = { id: number; title: string | null; has_pose?: boolean }

const roleQs = (role: Role) => (role ? `?role=${role}` : '')

export const progressKey = ['progress'] as const

export const useOverview = (role: Role) =>
  useQuery({ queryKey: [...progressKey, 'overview', role], queryFn: () => api<Overview>(`/api/progress/overview${roleQs(role)}`) })

export const usePractice = (enabled: boolean) =>
  useQuery({
    queryKey: [...progressKey, 'practice'],
    queryFn: () => api<{ sessions: PracticeSession[]; stats: PracticeStats }>('/api/progress/practice'),
    enabled,
  })

export const useTrackedVideos = (role: Role, enabled: boolean) =>
  useQuery({
    queryKey: [...progressKey, 'videos', role],
    queryFn: () => api<{ videos: TrackedVideo[] }>(`/api/progress/videos${roleQs(role)}`),
    enabled,
  })

export const useLibrary = (enabled: boolean) =>
  useQuery({
    queryKey: ['studio', 'picker-library'],
    queryFn: () => api<{ videos: LibraryVideo[] }>('/api/studio/library'),
    enabled,
  })

export const syncVideos = () => api<SyncResult>('/api/progress/sync', { method: 'POST', json: {} })

export const logPractice = (body: { practiced_on: string; minutes: number; focus: string; notes: string; video_id: string | null }) =>
  api<PracticeSession>('/api/progress/practice', { method: 'POST', json: body })

export const deletePractice = (id: number) => api<{ deleted: number }>(`/api/progress/practice/${id}`, { method: 'DELETE' })

export const addGoal = (body: { skill_key: string; target: number; deadline: string | null; note: string }) =>
  api<Goal>('/api/progress/goals', { method: 'POST', json: body })

export const setGoalStatus = (id: number, status: string) =>
  api<Goal>(`/api/progress/goals/${id}`, { method: 'PATCH', json: { status } })

export const deleteGoal = (id: number) => api<{ deleted: number }>(`/api/progress/goals/${id}`, { method: 'DELETE' })

export const setDancer = (videoId: number, dancer: number) =>
  api<{ video_id: number; dancer: number }>(`/api/progress/videos/${videoId}`, { method: 'PATCH', json: { dancer } })

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))
