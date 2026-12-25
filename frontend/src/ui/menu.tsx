// One action menu for the whole app. <Menu> is the floating list (fixed position, kept inside the
// viewport, keyboard: arrows / Home / End / Escape / Tab). <RowMenu> opens it from a "⋯" button;
// <Menu> with x/y opens it at the pointer (right-click or the keyboard context-menu key).
import { MoreHorizontal } from 'lucide-react'
import {
  useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'
import { Button } from './base'
import './menu.css'

export type MenuAction = {
  label: string
  icon?: ReactNode
  onSelect: () => void
  danger?: boolean
  disabled?: boolean
  /** Divider above this entry. */
  separated?: boolean
}
/** An action, or 'separator' for a divider. */
export type MenuItem = MenuAction | 'separator'

const enabledButtons = (el: HTMLElement | null) => [...(el?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])]

export function Menu({
  x,
  y,
  items,
  onClose,
  align = 'start',
  anchor,
}: {
  x: number
  y: number
  items: MenuItem[]
  onClose: () => void
  /** 'end': x is the menu's right edge (menus opened from a button on the right). */
  align?: 'start' | 'end'
  /** The element that toggles the menu: pressing it is not an outside click. */
  anchor?: HTMLElement | null
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null)
  const closeRef = useRef(onClose)
  const anchorRef = useRef(anchor)
  useLayoutEffect(() => {
    closeRef.current = onClose
    anchorRef.current = anchor
  })

  // Measure, then keep the menu inside the viewport (flip above the anchor when there's no room below).
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    const left = align === 'end' ? x - width : x
    setPos({
      left: Math.max(8, Math.min(left, window.innerWidth - width - 8)),
      top: y + height + 8 > window.innerHeight ? Math.max(8, y - height - 8) : y,
    })
  }, [x, y, align])

  // Focus the first item once the menu is visible (a hidden element can't take focus).
  const placed = pos !== null
  useLayoutEffect(() => {
    if (placed) enabledButtons(ref.current)[0]?.focus({ preventScroll: true })
  }, [placed])

  useEffect(() => {
    const close = () => closeRef.current()
    const onDown = (e: Event) => {
      const t = e.target as Node
      if (!ref.current?.contains(t) && !anchorRef.current?.contains(t)) close()
    }
    // Capture phase: Escape closes the menu only, not a dialog underneath it.
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        close()
      } else if (e.key === 'Tab') close()
    }
    // A scroll that was already under way when the menu opened (scroll-into-view) doesn't count.
    const opened = performance.now()
    const onScroll = (e: Event) => {
      if (performance.now() - opened > 250 && !ref.current?.contains(e.target as Node)) close()
    }
    document.addEventListener('mousedown', onDown, true)
    document.addEventListener('keydown', onKey, true)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', onScroll, true)
    return () => {
      document.removeEventListener('mousedown', onDown, true)
      document.removeEventListener('keydown', onKey, true)
      window.removeEventListener('resize', close)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [])

  function onKeyDown(e: ReactKeyboardEvent) {
    const buttons = enabledButtons(ref.current)
    if (!buttons.length) return
    const i = buttons.indexOf(document.activeElement as HTMLButtonElement)
    let next = -1
    if (e.key === 'ArrowDown') next = (i + 1) % buttons.length
    else if (e.key === 'ArrowUp') next = (i - 1 + buttons.length) % buttons.length
    else if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = buttons.length - 1
    if (next < 0) return
    e.preventDefault()
    buttons[next].focus()
  }

  // Portal events still bubble through the React tree: keep them away from the row behind.
  const stop = (e: ReactMouseEvent) => e.stopPropagation()

  return createPortal(
    <div
      ref={ref}
      className="menu"
      role="menu"
      style={pos ?? { left: 0, top: 0, visibility: 'hidden' }}
      onKeyDown={onKeyDown}
      onClick={stop}
      onDoubleClick={stop}
      onMouseDown={stop}
      onContextMenu={(e) => {
        e.preventDefault()
        e.stopPropagation()
      }}
    >
      {items.map((item, i) =>
        item === 'separator' ? (
          <div key={`sep-${i}`} className="menu__sep" role="separator" />
        ) : (
          <div key={`${item.label}-${i}`} role="none">
            {item.separated && i > 0 && <div className="menu__sep" role="separator" />}
            <button
              type="button"
              role="menuitem"
              className={item.danger ? 'menu__item menu__item--danger' : 'menu__item'}
              disabled={item.disabled}
              onClick={() => {
                closeRef.current()
                item.onSelect()
              }}
            >
              {item.icon}
              <span className="menu__label">{item.label}</span>
            </button>
          </div>
        ),
      )}
    </div>,
    document.body,
  )
}

/** "⋯" button that opens the menu under itself. Focus returns to the button when the menu closes. */
export function RowMenu({
  items,
  label,
  onOpenChange,
}: {
  items: MenuItem[]
  /** Accessible name of the button, e.g. "Actions for Report.pdf". */
  label: string
  onOpenChange?: (open: boolean) => void
}) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  const [btn, setBtn] = useState<HTMLButtonElement | null>(null)

  function set(next: { x: number; y: number } | null) {
    setAt(next)
    onOpenChange?.(!!next)
  }

  return (
    <span className="menu-anchor" onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
      <Button
        ref={setBtn}
        variant="ghost"
        size="sm"
        icon={<MoreHorizontal />}
        label={label}
        className="menu-trigger"
        aria-haspopup="menu"
        aria-expanded={!!at}
        onClick={(e) => {
          if (at) return set(null)
          const r = e.currentTarget.getBoundingClientRect()
          set({ x: r.right, y: r.bottom + 4 })
        }}
      />
      {at && (
        <Menu
          x={at.x}
          y={at.y}
          align="end"
          anchor={btn}
          items={items}
          onClose={() => {
            set(null)
            btn?.focus({ preventScroll: true })
          }}
        />
      )}
    </span>
  )
}
