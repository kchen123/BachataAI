// Studio API: folders, videos, uploads and pose analysis (backend/routers/videos.py, analysis.py).
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { AppConfig, PoseFrame } from './pose'

export type BodyFocus = 'upper' | 'lower' | 'full'

export type Folder = {
  id: number
  name: string
  parent_id: number | null
  user_id?: number
  position?: number | null
  created_at: string | null
}

export type Video = {
  id: number
  title: string
  folder_id: number | null
  filename?: string | null
  gcs_url: string | null
  thumbnail_url?: string | null
  has_pose?: boolean | null
  has_features?: boolean | null
  body_focus?: BodyFocus | null
  created_at: string | null
}

export type Crumb = { id: number; name: string }

export type Library = {
  folder: Folder | null
  breadcrumbs: Crumb[]
  folders: Folder[]
  videos: Video[]
  has_more: boolean
}

export type VideoPage = { videos: Video[]; has_more: boolean }

export type Progress = {
  status: 'running' | 'done' | 'error' | 'cancelled' | 'idle' | string
  percent?: number
  step?: string
}

/** A person found in the first frame by POST /detect (box and keypoints normalised 0..1). */
export type DetectedPerson = {
  x1: number
  y1: number
  x2: number
  y2: number
  center_x: number
  area: number
}

export type Role = 'lead' | 'follow'

export type AnalyzeBody = {
  sample_every_n?: number
  resolution?: number
  /** Detection index ("0", "1"…) → role. */
  person_roles?: Record<string, Role>
  max_persons?: number
}

export const PAGE_SIZE = 20

const qs = (params: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const libraryKey = ['studio', 'library'] as const

export const loadLibrary = (folderId: number | null, bodyFocus?: string) =>
  api<Library>(`/api/library${qs({ folder_id: folderId, body_focus: bodyFocus })}`)

/**
 * One folder's view. The first page comes from /api/library (folder, crumbs, subfolders, first
 * videos); "Load more" pages come from /api/videos/list?offset=.
 */
export function useLibrary(folderId: number | null, bodyFocus: string) {
  return useInfiniteQuery({
    queryKey: [...libraryKey, folderId, bodyFocus],
    initialPageParam: 0,
    queryFn: async ({ pageParam }): Promise<Library> => {
      if (pageParam === 0) return loadLibrary(folderId, bodyFocus)
      const page = await api<VideoPage>(`/api/videos/list${qs({ offset: pageParam, folder_id: folderId, body_focus: bodyFocus })}`)
      return { folder: null, breadcrumbs: [], folders: [], ...page }
    },
    getNextPageParam: (last, pages) => (last.has_more ? pages.reduce((n, p) => n + p.videos.length, 0) : undefined),
  })
}

export function useAppConfig() {
  return useQuery({ queryKey: ['studio', 'app-config'], queryFn: () => api<AppConfig>('/api/app-config'), staleTime: Infinity })
}

// ── Folders ──────────────────────────────────────────────────────────────────

export const createFolder = (name: string, parentId: number | null) =>
  api<Folder>('/api/folders', { method: 'POST', json: parentId !== null ? { name, parent_id: parentId } : { name } })

export const renameFolder = (id: number, name: string) => api<Folder>(`/api/folders/${id}`, { method: 'PATCH', json: { name } })

export const moveFolder = (id: number, to: number | null) =>
  api<Folder>(`/api/folders/${id}/move`, { method: 'PATCH', json: { folder_id: to } })

export const deleteFolder = (id: number) => api<void>(`/api/folders/${id}`, { method: 'DELETE' })

// ── Videos ───────────────────────────────────────────────────────────────────

export const renameVideo = (id: number, title: string) => api<Video>(`/api/videos/${id}`, { method: 'PATCH', json: { title } })

export const moveVideo = (id: number, to: number | null) =>
  api<Video>(`/api/videos/${id}/move`, { method: 'PATCH', json: { folder_id: to } })

export const deleteVideo = (id: number) => api<void>(`/api/videos/${id}`, { method: 'DELETE' })

export const makeThumbnail = (id: number) => api<{ thumbnail_url: string }>(`/api/videos/${id}/thumbnail`, { method: 'POST' })

export type UploadTicket = { upload_url: string; content_type: string; video: Video; warning?: string }

export const uploadUrl = (filename: string, folderId: number | null) =>
  api<UploadTicket>('/api/videos/upload-url', {
    method: 'POST',
    json: folderId !== null ? { filename, folder_id: folderId } : { filename },
  })

/**
 * PUT the file to the resumable GCS session with progress. As before the migration, the upload
 * counts as done once every byte was sent, even if the final response is unreadable (GCS CORS).
 */
export function putFile(ticket: UploadTicket, file: File, onProgress: (pct: number) => void, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    let sent = 0
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return
      sent = e.loaded
      onProgress(Math.round((e.loaded / e.total) * 100))
    }
    const finish = () => {
      if ((xhr.status >= 200 && xhr.status < 300) || sent >= file.size) resolve()
      else reject(new Error(xhr.status ? `Upload failed (HTTP ${xhr.status})` : 'Upload failed'))
    }
    xhr.onload = finish
    xhr.onerror = finish
    xhr.onabort = () => reject(new Error('Cancelled'))
    signal?.addEventListener('abort', () => xhr.abort())
    xhr.open('PUT', ticket.upload_url)
    xhr.setRequestHeader('Content-Type', ticket.content_type)
    xhr.send(file)
  })
}

// ── Analysis ─────────────────────────────────────────────────────────────────

export const getProgress = (id: number) => api<Progress>(`/api/videos/${id}/progress`)

export const detectPersons = (id: number) => api<{ persons: DetectedPerson[] }>(`/api/videos/${id}/detect`, { method: 'POST' })

export const startAnalysis = (id: number, body: AnalyzeBody) =>
  api<{ status: string; analysis_id: number }>(`/api/videos/${id}/analyze`, { method: 'POST', json: body })

export const cancelAnalysis = (id: number) => api<{ status: string }>(`/api/videos/${id}/analyze`, { method: 'DELETE' })

export const getPoseData = (id: number) => api<{ frames: PoseFrame[] }>(`/api/videos/${id}/pose-data`)

export const getRoleLabels = (id: number) => api<{ labels: Record<string, Role> | null }>(`/api/videos/${id}/role-labels`)

// ── Formatting ───────────────────────────────────────────────────────────────

export function formatDate(iso: string | null | undefined) {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

export const FOCUS_LABEL: Record<BodyFocus, string> = { upper: 'Upper body', lower: 'Lower body', full: 'Full body' }
