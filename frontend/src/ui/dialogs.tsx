// Standard dialogs built on <Modal>: a name prompt (create / rename), a confirm (danger by
// default) and a folder picker for "Move to…". Each one shows its own error and busy state and
// closes itself when the action succeeds.
import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Folder as FolderIcon, Home } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Button, Modal, Spinner } from './base'
import './dialogs.css'

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Text prompt: new folder, new item, rename. Enter submits; the backdrop closes it. */
export function NameDialog({
  title,
  tag,
  label = 'Name',
  placeholder,
  initial = '',
  submitLabel,
  confirmLabel,
  validate,
  extra,
  onSubmit,
  onClose,
}: {
  title: ReactNode
  /** Small grey label before the title (an item id). */
  tag?: ReactNode
  label?: string
  placeholder?: string
  initial?: string
  /** Primary button text. `confirmLabel` is accepted as an alias. Default "Create", or "Save" when renaming. */
  submitLabel?: string
  confirmLabel?: string
  /** Return an error message to block the submit. */
  validate?: (value: string) => string | null
  /** More fields under the name (e.g. an optional JSON import). */
  extra?: ReactNode
  onSubmit: (value: string) => Promise<unknown> | unknown
  onClose: () => void
}) {
  const [value, setValue] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const renaming = initial.trim() !== ''
  const unchanged = renaming && value.trim() === initial.trim()

  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.focus()
    // Select the name without its extension, like a file manager
    const dot = initial.lastIndexOf('.')
    el.setSelectionRange(0, dot > 0 ? dot : initial.length)
  }, [initial])

  async function submit(e: FormEvent) {
    e.preventDefault()
    const v = value.trim()
    if (!v || busy || unchanged) return
    const problem = validate?.(v)
    if (problem) return setError(problem)
    setBusy(true)
    setError(null)
    try {
      await onSubmit(v)
      onClose()
    } catch (err) {
      setError(message(err))
      setBusy(false)
    }
  }

  return (
    <Modal
      size="sm"
      closeOnBackdrop
      title={
        tag === undefined ? (
          title
        ) : (
          <>
            <span className="modal__tag">{tag}</span>
            {title}
          </>
        )
      }
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="ui-name-form" disabled={!value.trim() || busy || unchanged}>
            {busy ? 'Saving…' : (submitLabel ?? confirmLabel ?? (renaming ? 'Save' : 'Create'))}
          </Button>
        </>
      }
    >
      <form id="ui-name-form" className="form-stack" onSubmit={submit}>
        <label className="field">
          {label}
          <input
            ref={inputRef}
            className="input"
            value={value}
            placeholder={placeholder}
            autoComplete="off"
            maxLength={200}
            onChange={(e) => {
              setValue(e.target.value)
              setError(null)
            }}
          />
        </label>
        {extra}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
      </form>
    </Modal>
  )
}

/** Confirm before an action; `tone="danger"` (default) for deletes. */
export function ConfirmDialog({
  title,
  message: body,
  children,
  confirmLabel = 'Delete',
  busyLabel,
  tone = 'danger',
  onConfirm,
  onClose,
}: {
  title: ReactNode
  message?: ReactNode
  children?: ReactNode
  confirmLabel?: string
  busyLabel?: string
  tone?: 'danger' | 'primary'
  onConfirm: () => Promise<unknown> | unknown
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (err) {
      setError(message(err))
      setBusy(false)
    }
  }

  return (
    <Modal
      size="sm"
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button autoFocus variant={tone} onClick={confirm} disabled={busy}>
            {busy ? (busyLabel ?? (tone === 'danger' ? 'Deleting…' : 'Working…')) : confirmLabel}
          </Button>
        </>
      }
    >
      <div className="confirm">
        {typeof body === 'string' ? <p>{body}</p> : body}
        {children}
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </Modal>
  )
}

export type PickerFolder = { id: number; name: string }
/** What a folder picker needs from one folder: where it is and what's inside. */
export type PickerLevel = { folder: PickerFolder | null; breadcrumbs: PickerFolder[]; folders: PickerFolder[] }

/**
 * Browse a folder tree and pick a destination. Generic: `load` reads one level (null = top).
 * The folder being moved (`exclude`) is hidden, so a folder can't go inside itself.
 */
export function MoveDialog({
  title,
  rootName,
  scope,
  load,
  start,
  exclude,
  onMove,
  onClose,
}: {
  title: ReactNode
  /** Name of the top level ("Files", "Library"). */
  rootName: string
  /** Cache key for the loader, e.g. "files". */
  scope: string
  load: (folderId: number | null) => Promise<PickerLevel>
  /** Folder the item is in now (null = top level). */
  start: number | null
  exclude?: number
  onMove: (to: number | null, toName: string) => Promise<unknown> | unknown
  onClose: () => void
}) {
  const [at, setAt] = useState<number | null>(start)
  const level = useQuery({ queryKey: ['ui-folder-picker', scope, at], queryFn: () => load(at), gcTime: 0 })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const data = level.data
  const atName = at === null ? rootName : (data?.folder?.name ?? '…')
  const folders = (data?.folders ?? []).filter((f) => f.id !== exclude)

  async function move() {
    setBusy(true)
    setError(null)
    try {
      await onMove(at, atName)
      onClose()
    } catch (err) {
      setError(message(err))
      setBusy(false)
    }
  }

  return (
    <Modal
      size="sm"
      closeOnBackdrop
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={move} disabled={at === start || busy || !data}>
            {busy ? 'Moving…' : at === start ? 'Already here' : `Move to ${atName}`}
          </Button>
        </>
      }
    >
      <nav className="picker__crumbs" aria-label="Destination">
        <button type="button" onClick={() => setAt(null)} className="picker__crumb" aria-current={at === null ? 'location' : undefined}>
          <Home />
          {rootName}
        </button>
        {(data?.breadcrumbs ?? []).map((c) => (
          <span key={c.id} className="picker__crumbpart">
            <ChevronRight className="picker__sep" aria-hidden />
            <button type="button" onClick={() => setAt(c.id)} className="picker__crumb" aria-current={c.id === at ? 'location' : undefined}>
              {c.name}
            </button>
          </span>
        ))}
      </nav>
      <div className="picker__list">
        {level.isPending && <Spinner />}
        {level.isError && <div className="picker__empty">{message(level.error)}</div>}
        {data && folders.length === 0 && <div className="picker__empty">No subfolders here</div>}
        {folders.map((f) => (
          <button key={f.id} type="button" className="picker__row" onClick={() => setAt(f.id)}>
            <FolderIcon className="picker__icon" />
            <span className="picker__name">{f.name}</span>
            <ChevronRight className="picker__chev" />
          </button>
        ))}
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </Modal>
  )
}

/** Alias: the folder picker under its descriptive name. */
