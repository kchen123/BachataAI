// Toasts: short notices after an action (created, moved, deleted) and errors. The store is in
// toast-store.ts; <ToastProvider> (once per page tree) draws the stack.
import { X } from 'lucide-react'
import { useSyncExternalStore, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Button } from './base'
import { dismissToast, snapshot, subscribe } from './toast-store'
import './toast.css'

/** Renders its children plus the toast stack (bottom right). */
export function ToastProvider({ children }: { children?: ReactNode }) {
  const list = useSyncExternalStore(subscribe, snapshot, snapshot)
  return (
    <>
      {children}
      {createPortal(
        <div className="toasts" aria-live="polite">
          {list.map((t) => (
            <div key={t.id} className={`toast toast--${t.tone}`} role={t.tone === 'error' ? 'alert' : 'status'}>
              <div className="toast__text">
                <strong>{t.title}</strong>
                {t.detail && <span>{t.detail}</span>}
              </div>
              <Button variant="ghost" size="sm" icon={<X />} label="Dismiss" onClick={() => dismissToast(t.id)} />
            </div>
          ))}
        </div>,
        document.body,
      )}
    </>
  )
}
