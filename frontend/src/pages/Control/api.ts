// Data access for the Control page (admin only). Routes: backend/routers/admin.py,
// backend/routers/analysis.py (pose data, move matching, backfill) and backend/routers/poc.py.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '../../api/client'

// ── Shapes ───────────────────────────────────────────────────────────────────

type Num = number | string | null

export type AdminUser = {
  id: number
  username: string
  display_name: string | null
  email: string | null
  role: 'admin' | 'user'
  created_at: string | null
  tier_id: number | null
  tier_name: string | null
  video_count: number
  analysis_count: number
}

export type Tier = { id: number; name: string; month_rev: Num; year_rev: Num }

export type Video = {
  id: number
  title: string | null
  gcs_url: string | null
  thumbnail_url: string | null
  has_features?: boolean
}

export type Overview = {
  stats: { users: number; videos: number; analyses_done: number; analyses_running: number; analyses_error: number }
  users: AdminUser[]
  tiers: Tier[]
  analyzed_videos: Video[]
}

export type ConfigRow = { key: string; value: unknown; updated_at: string | null }

export type Match = {
  video_id: number
  start_sec: number
  end_sec: number
  score: number
  title?: string
  thumbnail_url?: string
  gcs_url?: string
}

export type Keypoint = { x: number; y: number; visibility?: number }
export type PosePerson = { keypoints?: Record<string, Keypoint>; label?: string }
export type PoseFrame = { timestamp_sec?: number; persons?: PosePerson[] }
export type PoseData = { fps?: number; frames: PoseFrame[] }

export type PocProgress = { status: 'pending' | 'running' | 'done' | 'error' | string; percent: number; step?: string; result_url?: string }

// ── Overview (stats, users, tiers, analysed videos) ──────────────────────────

const overviewKey = ['control', 'overview'] as const

export const useOverview = () => useQuery({ queryKey: overviewKey, queryFn: () => api<Overview>('/api/admin/overview') })

export function useRefreshOverview() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: overviewKey })
}

// ── Users and tiers ──────────────────────────────────────────────────────────

export type UserBody = {
  username: string
  display_name: string
  email: string
  role: 'admin' | 'user'
  tier_id: number | null
  password?: string
}

export const createUser = (body: UserBody) => api<AdminUser>('/api/admin/users', { method: 'POST', json: body })
export const updateUser = (id: number, body: UserBody) => api<AdminUser>(`/api/admin/users/${id}`, { method: 'PATCH', json: body })
export const deleteUser = (id: number) => api<void>(`/api/admin/users/${id}`, { method: 'DELETE' })

export type TierBody = { name: string; month_rev: number; year_rev: number }

export const createTier = (body: TierBody) => api<Tier>('/api/admin/tiers', { method: 'POST', json: body })
export const updateTier = (id: number, body: TierBody) => api<Tier>(`/api/admin/tiers/${id}`, { method: 'PATCH', json: body })
export const deleteTier = (id: number) => api<void>(`/api/admin/tiers/${id}`, { method: 'DELETE' })

// ── Global configs ───────────────────────────────────────────────────────────

export const configsKey = ['control', 'configs'] as const
const configPath = (key: string) => `/api/admin/configs/${encodeURIComponent(key)}`

export const useConfigs = () => useQuery({ queryKey: configsKey, queryFn: () => api<ConfigRow[]>('/api/admin/configs') })
export const getConfig = (key: string) => api<unknown>(configPath(key))
export const saveConfig = (key: string, value: unknown) => api<{ status: string }>(configPath(key), { method: 'PUT', json: value })
export const deleteConfig = (key: string) => api<void>(configPath(key), { method: 'DELETE' })

// ── Analysis: move matching and pose data ────────────────────────────────────

export const computeFeatures = (videoId: number) =>
  api<{ status: string }>(`/api/videos/${videoId}/compute-features`, { method: 'POST' })

export const findSimilar = (videoId: number, body: { start_sec: number; end_sec: number; person_id: number; top_k: number }) =>
  api<{ matches: Match[]; message?: string }>(`/api/videos/${videoId}/find-similar`, { method: 'POST', json: body })

export const computeAllFeatures = () => api<{ computed: number; errors: number }>('/api/admin/compute-all-features', { method: 'POST' })

export const getPoseData = (videoId: number) => api<PoseData>(`/api/videos/${videoId}/pose-data`)

// ── AIGC proof of concept (anime conversion) ─────────────────────────────────

/** Upload through the server. XHR rather than fetch, for upload progress (0..1). */
export function pocUpload(file: File, onProgress: (fraction: number) => void): Promise<{ blob_name: string; job_id: string }> {
  return new Promise((resolve, reject) => {
    const form = new FormData()
    form.append('file', file)
    const xhr = new XMLHttpRequest()
    xhr.upload.addEventListener('progress', (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total)
    })
    xhr.addEventListener('load', () => {
      let body: { detail?: unknown; error?: unknown } & Record<string, unknown> = {}
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        /* non-JSON body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as unknown as { blob_name: string; job_id: string })
      else {
        const msg = body.error ?? body.detail ?? `Upload failed: HTTP ${xhr.status}`
        reject(new ApiError(xhr.status, typeof msg === 'string' ? msg : JSON.stringify(msg)))
      }
    })
    xhr.addEventListener('error', () => reject(new Error('Upload network error')))
    xhr.open('POST', '/api/poc/upload')
    xhr.withCredentials = true
    xhr.send(form)
  })
}

export const pocConvert = (body: { blob_name: string; job_id: string; sample_every_n: number; strength: number }) =>
  api<{ ok: boolean; job_id: string; status: number }>('/api/poc/convert', { method: 'POST', json: body })

export const pocProgress = (jobId: string) => api<PocProgress>(`/api/poc/progress/${encodeURIComponent(jobId)}`)

// ── Formatting ───────────────────────────────────────────────────────────────

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** m:ss */
export function fmtTime(s: number) {
  const m = Math.floor(s / 60)
  const sec = Math.floor(s % 60)
  return `${m}:${sec < 10 ? '0' : ''}${sec}`
}

/** Parse the server's datetime strings ("2025-01-02 03:04:05.123+00:00" or ISO). */
export function parseDateTime(v: string | null | undefined): Date | null {
  if (!v) return null
  const d = new Date(v.includes('T') ? v : v.replace(' ', 'T'))
  return Number.isNaN(d.getTime()) ? null : d
}

/** "Jan 02, 2025" */
export function fmtDate(v: string | null | undefined) {
  const d = parseDateTime(v)
  return d ? d.toLocaleDateString('en-US', { month: 'short', day: '2-digit', year: 'numeric' }) : ''
}

export const videoName = (v: { id: number; title?: string | null }) => v.title || `Video #${v.id}`
