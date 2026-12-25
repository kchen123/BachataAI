// Folder-browser state: view / sort preferences, sorting and filtering, drag and drop.
import { useState, type DragEvent } from 'react'

// ── View and sort preferences ─────────────────────────────────────────────────

export type BrowserView = 'list' | 'grid'
export type BrowserSort = 'name-asc' | 'name-desc' | 'date-desc' | 'date-asc'
export const SORTS: { key: BrowserSort; label: string }[] = [
  { key: 'name-asc', label: 'Name, A to Z' },
  { key: 'name-desc', label: 'Name, Z to A' },
  { key: 'date-desc', label: 'Newest first' },
  { key: 'date-asc', label: 'Oldest first' },
]

function read<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = localStorage.getItem(key) as T | null
    return v && allowed.includes(v) ? v : fallback
  } catch {
    return fallback
  }
}
function write(key: string, v: string) {
  try {
    localStorage.setItem(key, v)
  } catch {
    /* storage blocked */
  }
}

/** View and sort, remembered in localStorage as `${prefix}View` / `${prefix}Sort`. */
export function useBrowserPrefs(prefix: string) {
  const [view, setViewState] = useState<BrowserView>(() => read(`${prefix}View`, ['list', 'grid'] as const, 'list'))
  const [sort, setSortState] = useState<BrowserSort>(() => read(`${prefix}Sort`, SORTS.map((s) => s.key), 'name-asc'))
  return {
    view,
    sort,
    setView: (v: BrowserView) => {
      setViewState(v)
      write(`${prefix}View`, v)
    },
    setSort: (s: BrowserSort) => {
      setSortState(s)
      write(`${prefix}Sort`, s)
    },
  }
}

const time = (s: string | null | undefined) => {
  const t = s ? Date.parse(s) : NaN
  return Number.isNaN(t) ? 0 : t
}

/** Sort by name (natural order, case-insensitive) or creation date. */
export function sortEntries<T>(items: T[], sort: BrowserSort, name: (t: T) => string, created: (t: T) => string | null | undefined) {
  const [key, dir] = sort.split('-') as ['name' | 'date', 'asc' | 'desc']
  const sign = dir === 'asc' ? 1 : -1
  return [...items].sort(
    (a, b) =>
      sign *
      (key === 'name'
        ? name(a).localeCompare(name(b), undefined, { numeric: true, sensitivity: 'base' })
        : time(created(a)) - time(created(b))),
  )
}

/** Items whose name contains the query (case-insensitive). */
export const filterByName = <T,>(items: T[], query: string, name: (t: T) => string) => {
  const q = query.trim().toLowerCase()
  return q ? items.filter((i) => name(i).toLowerCase().includes(q)) : items
}

// ── Drag and drop onto folders ────────────────────────────────────────────────

/** What is being dragged: `kind` is the page's own word ("folder", "item", "paper"…). */
export type DragItem = { key: string; kind: string; id: number; name: string; isFolder: boolean }

export type FolderDnd = ReturnType<typeof useFolderDnd>

/**
 * Drag entries onto folder rows, cards or breadcrumbs. A drop is refused onto the folder being
 * dragged and onto the folder already shown (`current`, null = top level).
 */
export function useFolderDnd({
  current,
  onMove,
}: {
  current: number | null
  onMove: (item: DragItem, to: number | null, toName: string) => void
}) {
  const [dragging, setDragging] = useState<DragItem | null>(null)
  const [dropKey, setDropKey] = useState<string | null>(null)

  const accepts = (to: number | null) => !!dragging && !(dragging.isFolder && dragging.id === to) && to !== current

  return {
    dragging,
    dropKey,
    dragProps: (item: DragItem) => ({
      draggable: true,
      onDragStart: (e: DragEvent) => {
        e.dataTransfer.effectAllowed = 'move'
        e.dataTransfer.setData('text/plain', item.key)
        setDragging(item)
      },
      onDragEnd: () => {
        setDragging(null)
        setDropKey(null)
      },
    }),
    /** Props that make an element a drop target for folder `to` (null = top level). */
    dropProps: (key: string, to: number | null, toName: string) => ({
      onDragOver: (e: DragEvent) => {
        if (!accepts(to)) return
        e.preventDefault()
        e.dataTransfer.dropEffect = 'move'
        if (dropKey !== key) setDropKey(key)
      },
      onDragLeave: (e: DragEvent) => {
        if (!(e.currentTarget as Node).contains(e.relatedTarget as Node)) setDropKey((k) => (k === key ? null : k))
      },
      onDrop: (e: DragEvent) => {
        e.preventDefault()
        const item = dragging
        setDropKey(null)
        setDragging(null)
        if (item && accepts(to)) onMove(item, to, toName)
      },
    }),
  }
}

