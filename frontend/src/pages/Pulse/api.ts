// Data access for Pulse. Routes: core/api/pulse.py (Flask) / backend/routers/pulse.py.
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'

/** Item kinds, in the order of core/pulse/feed.KINDS. */
export const KINDS = ['event', 'song', 'artist', 'performance', 'news', 'tip'] as const
export type Kind = (typeof KINDS)[number]
export const STATUSES = ['published', 'draft', 'archived'] as const

export type PulseItem = {
  id: number
  kind: string
  title: string
  url: string | null
  summary: string | null
  tags: string[] | null
  bpm: number | null
  event_date: string | null
  location: string | null
  source_name: string | null
  status: string
  saved?: boolean
  in_practice_range?: boolean
}

export type TagCount = { tag: string; count: number }
export type PracticeRange = { low: number; high: number } | null

export type ItemsResponse = { items: PulseItem[]; tags: TagCount[]; practice_range: PracticeRange }

export type Scene = {
  songs: number
  median_bpm: number | null
  practice_range: PracticeRange
  avg_breaks: number | null
  tempo_bands: { band: string; count: number }[]
  sections: { kind: string; songs: number }[]
  songs_with_breaks: number
  basis: string
}

export type Digest = { text: string; polished: boolean }

export type ItemFilter = { kind: string; tag: string; q: string; upcoming: boolean; saved: boolean }

function qs(f: ItemFilter) {
  const p = new URLSearchParams()
  if (f.kind) p.set('kind', f.kind)
  if (f.tag) p.set('tag', f.tag)
  if (f.q) p.set('q', f.q)
  if (f.upcoming) p.set('upcoming', '1')
  if (f.saved) p.set('saved', '1')
  return p.toString()
}

export const itemsKey = ['pulse', 'items'] as const

export const useItems = (f: ItemFilter) =>
  useQuery({ queryKey: [...itemsKey, f], queryFn: () => api<ItemsResponse>(`/api/pulse/items?${qs(f)}`) })

export const setSaved = (id: number, saved: boolean) =>
  api<{ id: number; saved: boolean }>(`/api/pulse/items/${id}/save`, { method: saved ? 'POST' : 'DELETE' })

export const useScene = (enabled: boolean) =>
  useQuery({ queryKey: ['pulse', 'scene'], queryFn: () => api<Scene>('/api/pulse/scene'), enabled })

export const getDigest = (polish: boolean) => api<Digest>(`/api/pulse/digest${polish ? '?polish=1' : ''}`)

// ── Admin ────────────────────────────────────────────────────────────────────

export const adminItemsKey = ['pulse', 'admin-items'] as const

export const useAdminItems = (enabled: boolean) =>
  useQuery({
    queryKey: adminItemsKey,
    queryFn: () => api<{ items: PulseItem[] }>('/api/admin/pulse/items'),
    enabled,
  })

/** Form body as the Flask page sends it: strings straight from the inputs. */
export type ItemBody = {
  kind: string
  title: string
  url: string
  summary: string
  tags: string
  bpm: string
  event_date: string
  location: string
  source_name: string
  status: string
}

export const createItem = (body: ItemBody) => api<PulseItem>('/api/admin/pulse/items', { method: 'POST', json: body })
export const updateItem = (id: number, body: ItemBody) =>
  api<PulseItem>(`/api/admin/pulse/items/${id}`, { method: 'PATCH', json: body })
export const deleteItem = (id: number) => api<{ deleted: number }>(`/api/admin/pulse/items/${id}`, { method: 'DELETE' })
export const seedTips = () => api<{ added: number }>('/api/admin/pulse/seed-tips', { method: 'POST', json: {} })

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Only absolute http(s) links are rendered as links. */
export const safeUrl = (u: string | null | undefined) => (u && /^https?:\/\//i.test(u) ? u : null)
