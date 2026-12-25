// Toast store: one list for the whole app. toast() works anywhere; <ToastProvider> draws it.
export type ToastTone = 'info' | 'success' | 'error'
export type ToastInput = { title: string; detail?: string; tone?: ToastTone }
type Toast = Required<Pick<ToastInput, 'title' | 'tone'>> & { detail?: string; id: number }

let toasts: Toast[] = []
let nextId = 1
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

export function dismissToast(id: number) {
  toasts = toasts.filter((t) => t.id !== id)
  emit()
}

/** Show a toast. Errors stay 8 s, everything else 5 s; at most four on screen. */
export function toast(input: ToastInput | string) {
  const t = typeof input === 'string' ? { title: input } : input
  const id = nextId++
  toasts = [...toasts, { id, title: t.title, detail: t.detail, tone: t.tone ?? 'success' }].slice(-4)
  emit()
  setTimeout(() => dismissToast(id), t.tone === 'error' ? 8000 : 5000)
  return id
}

/** The toast function, for components that prefer a hook. */
export const useToast = () => toast

export const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}
export const snapshot = () => toasts

