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

// ── Studio Pro: deep links, markers, musicality grid, repertoire tags (core/api/studio.py) ────

/** A video as /api/studio/library and /api/studio/videos/<id> give it (authorised /media URLs). */
export type StudioVideoCard = {
  id: number
  title: string
  folder_id: number | null
  has_pose: boolean
  duration_sec?: number | null
  url: string | null
  thumbnail_url?: string | null
  created_at: string | null
}

export const getStudioVideo = (id: number) => api<StudioVideoCard>(`/api/studio/videos/${id}`)

export const getStudioLibrary = (poseOnly = false) =>
  api<{ videos: StudioVideoCard[] }>(`/api/studio/library${poseOnly ? '?pose=1' : ''}`)

/** The player's Video shape for a deep-linked card. */
export const cardToVideo = (c: StudioVideoCard): Video => ({
  id: c.id,
  title: c.title,
  folder_id: c.folder_id,
  gcs_url: c.url,
  thumbnail_url: c.thumbnail_url ?? null,
  has_pose: c.has_pose,
  created_at: c.created_at,
})

export type MarkerKind = 'note' | 'highlight' | 'mistake' | 'drill' | 'loop' | 'move'

export type Marker = {
  id: number
  video_id: number
  t_sec: number
  t_end_sec: number | null
  kind: MarkerKind
  label: string | null
  note: string | null
  created_at?: string | null
  updated_at?: string | null
}

export type MarkerBody = {
  t_sec?: number
  t_end_sec?: number | null
  kind?: MarkerKind
  label?: string | null
  note?: string | null
}

export const listMarkers = (videoId: number) => api<{ markers: Marker[] }>(`/api/videos/${videoId}/markers`)
export const addMarker = (videoId: number, body: MarkerBody) =>
  api<Marker>(`/api/videos/${videoId}/markers`, { method: 'POST', json: body })
export const editMarker = (id: number, body: MarkerBody) => api<Marker>(`/api/markers/${id}`, { method: 'PATCH', json: body })
export const deleteMarker = (id: number) => api<{ deleted: number }>(`/api/markers/${id}`, { method: 'DELETE' })

export type MusicSection = { start: number; end: number; label?: string | null; kind?: string | null }
/** Compact Musicality analysis: the beat grid with its 1–8 counts and song sections (estimates). */
export type MusicGrid = { bpm: number; beats: number[]; counts: number[]; sections?: MusicSection[] }

export const getMusicGrid = (videoId: number) => api<MusicGrid>(`/api/videos/${videoId}/musicality?compact=1`)

export type MoveOption = { key: string; title: string }
export const getMoves = () => api<{ moves: MoveOption[] }>('/api/knowledge/moves')

export type TagBody = { video_id: number; move_key: string; start_sec: number; end_sec: number | null }
export const tagMove = (body: TagBody) =>
  api<{ move?: { added_to_library?: boolean } }>('/api/repertoire/instances', { method: 'POST', json: body })
