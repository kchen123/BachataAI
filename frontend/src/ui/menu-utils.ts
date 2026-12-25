import type { MouseEvent } from 'react'

/** Where a right-click (or the context-menu key, which reports 0,0) should open a menu. */
export function contextPoint(e: MouseEvent) {
  e.preventDefault()
  let { clientX: x, clientY: y } = e
  if (x === 0 && y === 0) {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
    x = r.left + 24
    y = r.bottom
  }
  return { x, y }
}

