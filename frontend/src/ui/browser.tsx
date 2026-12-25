// Folder-browser building blocks shared by Files, Library and Policies: breadcrumbs (drop
// targets), list / grid toggle, sort control, the entry list (table rows or cards) with a row
// menu and right-click menu, drag and drop onto folders, and a loading skeleton.
import { ChevronRight, LayoutGrid, List } from 'lucide-react'
import { useState, type MouseEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Segmented } from './base'
import { SORTS, type BrowserSort, type BrowserView, type DragItem, type FolderDnd } from './browser-state'
import { cx } from './cx'
import { Menu, RowMenu, type MenuItem } from './menu'
import { contextPoint } from './menu-utils'
import './browser.css'

export function ViewToggle({ value, onChange }: { value: BrowserView; onChange: (v: BrowserView) => void }) {
  return (
    <span className="view-toggle">
      <Segmented
        value={value}
        onChange={onChange}
        items={[
          { key: 'list', label: <span className="view-toggle__icon" title="List view"><List aria-hidden /><span className="sr-only">List view</span></span> },
          { key: 'grid', label: <span className="view-toggle__icon" title="Grid view"><LayoutGrid aria-hidden /><span className="sr-only">Grid view</span></span> },
        ]}
      />
    </span>
  )
}

export function SortSelect({ value, onChange }: { value: BrowserSort; onChange: (s: BrowserSort) => void }) {
  return (
    <select className="input sort-select" value={value} onChange={(e) => onChange(e.target.value as BrowserSort)} aria-label="Sort by">
      {SORTS.map((s) => (
        <option key={s.key} value={s.key}>
          {s.label}
        </option>
      ))}
    </select>
  )
}

// ── Breadcrumbs ───────────────────────────────────────────────────────────────

/** Root › folder › folder. Every crumb but the current one is a drop target when `dnd` is given. */
export function Breadcrumbs({
  rootName,
  rootHref,
  crumbs,
  href,
  dnd,
}: {
  rootName: string
  rootHref: string
  crumbs: { id: number; name: string }[]
  href: (id: number) => string
  dnd?: FolderDnd
}) {
  const drop = (key: string, to: number | null, name: string) => (dnd ? dnd.dropProps(key, to, name) : {})
  const cls = (key: string) => cx('crumbs__item', dnd?.dropKey === key && 'is-drop')
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      <Link to={rootHref} className={cls('crumb:root')} aria-current={crumbs.length === 0 ? 'page' : undefined} {...drop('crumb:root', null, rootName)}>
        {rootName}
      </Link>
      {crumbs.map((c, i) => (
        <span key={c.id} className="crumbs__part">
          <ChevronRight className="crumbs__sep" aria-hidden />
          <Link
            to={href(c.id)}
            className={cls(`crumb:${c.id}`)}
            aria-current={i === crumbs.length - 1 ? 'page' : undefined}
            {...drop(`crumb:${c.id}`, c.id, c.name)}
          >
            {c.name}
          </Link>
        </span>
      ))}
    </nav>
  )
}

// ── Entries: list rows and grid cards ─────────────────────────────────────────

export type BrowserEntry = {
  /** Unique across folders and items, e.g. "folder:12". */
  key: string
  name: string
  icon: ReactNode
  /** Icon tint: folder, paper, policy, file, code, data, pdf, image, video. */
  tone?: string
  /** Opens by navigating here… */
  href?: string
  /** …or by calling this. Neither: not openable (the name is plain text). */
  onOpen?: () => void
  /** Set for folders: entries can be dropped onto it. */
  folderId?: number
  /** Set to make the entry draggable. */
  drag?: DragItem
  /** Small flags after the name (shared, PPTX on…). */
  badges?: ReactNode
  /** One line under the name on cards and on narrow screens ("Folder", "1.2 MB", "320 words"). */
  sub?: ReactNode
  /** List cells after the name, one per column. */
  cells: ReactNode[]
  menu: MenuItem[]
}

export type BrowserColumn = { label: string; num?: boolean; width?: number; /** hidden on narrow screens */ hideSm?: boolean }

export function EntryBrowser({
  view,
  columns,
  entries,
  label,
  dnd,
}: {
  view: BrowserView
  columns: BrowserColumn[]
  entries: BrowserEntry[]
  /** Accessible name of the list. */
  label: string
  dnd?: FolderDnd
}) {
  const navigate = useNavigate()
  const [ctx, setCtx] = useState<{ key: string; x: number; y: number } | null>(null)
  const [menuKey, setMenuKey] = useState<string | null>(null)
  const ctxEntry = ctx ? entries.find((e) => e.key === ctx.key) : undefined

  const open = (e: BrowserEntry) => {
    if (e.onOpen) e.onOpen()
    else if (e.href) navigate(e.href)
  }

  function rowProps(e: BrowserEntry) {
    return {
      'data-testid': e.key,
      className: cx(
        view === 'grid' ? 'entry-card' : 'entry-row',
        (e.href || e.onOpen) && 'is-openable',
        dnd?.dragging?.key === e.key && 'is-dragging',
        dnd?.dropKey === e.key && 'is-drop',
        (ctx?.key === e.key || menuKey === e.key) && 'is-active',
      ),
      onClick: () => open(e),
      onContextMenu: (ev: MouseEvent) => setCtx({ key: e.key, ...contextPoint(ev) }),
      ...(e.drag && dnd ? dnd.dragProps(e.drag) : {}),
      ...(e.folderId !== undefined && dnd ? dnd.dropProps(e.key, e.folderId, e.name) : {}),
    }
  }

  function name(e: BrowserEntry, cls: string) {
    const stop = (ev: MouseEvent) => ev.stopPropagation()
    if (e.href)
      return (
        <Link to={e.href} className={cls} title={e.name} draggable={false} onClick={stop}>
          {e.name}
        </Link>
      )
    if (e.onOpen)
      return (
        <button
          type="button"
          className={cls}
          title={e.name}
          onClick={(ev) => {
            stop(ev)
            e.onOpen!()
          }}
        >
          {e.name}
        </button>
      )
    return (
      <span className={cls} title={e.name}>
        {e.name}
      </span>
    )
  }

  const icon = (e: BrowserEntry, large?: boolean) => (
    <span className={cx('entry-icon', `entry-icon--${e.tone ?? 'file'}`, large && 'entry-icon--lg')} aria-hidden>
      {e.icon}
    </span>
  )
  const menu = (e: BrowserEntry) => (
    <RowMenu label={`Actions for ${e.name}`} items={e.menu} onOpenChange={(o) => setMenuKey(o ? e.key : null)} />
  )

  return (
    <>
      {view === 'list' ? (
        <div className="table-wrap">
          <table className="table entry-table" aria-label={label}>
            <thead>
              <tr>
                <th>Name</th>
                {columns.map((c, i) => (
                  <th key={i} className={cx(c.num && 'num', c.hideSm && 'hide-sm')} style={c.width ? { width: c.width } : undefined}>
                    {c.label}
                  </th>
                ))}
                <th aria-label="Actions" style={{ width: 52 }} />
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.key} {...rowProps(e)}>
                  <td>
                    <span className="entry-name">
                      {icon(e)}
                      <span className="entry-name__main">
                        <span className="entry-name__line">
                          {name(e, 'entry-name__text')}
                          {e.badges}
                        </span>
                        {e.sub && <span className="entry-name__sub">{e.sub}</span>}
                      </span>
                    </span>
                  </td>
                  {e.cells.map((cell, i) => (
                    <td key={i} className={cx(columns[i]?.num && 'num', columns[i]?.hideSm && 'hide-sm', 'entry-cell')}>
                      {cell}
                    </td>
                  ))}
                  <td className="entry-menu">{menu(e)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="entry-grid" role="list" aria-label={label}>
          {entries.map((e) => (
            <div key={e.key} role="listitem" {...rowProps(e)}>
              {icon(e, true)}
              <span className="entry-card__menu">{menu(e)}</span>
              {name(e, 'entry-card__name')}
              <span className="entry-card__meta">
                {e.sub}
                {e.badges}
              </span>
            </div>
          ))}
        </div>
      )}
      {ctx && ctxEntry && <Menu x={ctx.x} y={ctx.y} items={ctxEntry.menu} onClose={() => setCtx(null)} />}
    </>
  )
}

/** Placeholder rows or cards while a folder loads. */
export function EntrySkeleton({ view }: { view: BrowserView }) {
  const n = 6
  if (view === 'grid')
    return (
      <div className="entry-grid" aria-busy="true" aria-label="Loading">
        {Array.from({ length: n }, (_, i) => (
          <div key={i} className="entry-card skeleton">
            <span className="skeleton__block entry-icon--lg" />
            <span className="skeleton__block skeleton__line" style={{ width: `${50 + ((i * 17) % 35)}%` }} />
          </div>
        ))}
      </div>
    )
  return (
    <div className="table-wrap" aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="skeleton skeleton--row">
          <span className="skeleton__block skeleton__icon" />
          <span className="skeleton__block skeleton__line" style={{ width: `${30 + ((i * 17) % 35)}%` }} />
        </div>
      ))}
    </div>
  )
}
