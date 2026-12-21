// Shared UI building blocks. Pages compose these instead of styling their own buttons, tabs and bars.
import { Search as SearchIcon, X } from 'lucide-react'
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode, type Ref } from 'react'
import { cx } from './cx'
import './ui.css'


type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md'
  icon?: ReactNode
  /** Icon-only button: pass the accessible name as `label`. */
  label?: string
  ref?: Ref<HTMLButtonElement>
}

export function Button({ variant = 'secondary', size = 'md', icon, label, className, children, ...rest }: ButtonProps) {
  const iconOnly = !children && !!icon
  return (
    <button
      type="button"
      aria-label={iconOnly ? label : undefined}
      title={iconOnly ? label : rest.title}
      className={cx('btn', `btn--${variant}`, size === 'sm' && 'btn--sm', iconOnly && 'btn--icon', className)}
      {...rest}
    >
      {icon}
      {children}
    </button>
  )
}

export type TabItem<K extends string> = { key: K; label: ReactNode; count?: number }

/** Underline tabs: moving between sections of a page. */
export function Tabs<K extends string>({
  items,
  value,
  onChange,
  flush,
}: {
  items: TabItem<K>[]
  value: K
  onChange: (key: K) => void
  flush?: boolean
}) {
  return (
    <div role="tablist" className={cx('tabs', flush && 'tabs--flush')}>
      {items.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={t.key === value} className="tab" onClick={() => onChange(t.key)}>
          {t.label}
          {t.count !== undefined && <Badge>{t.count}</Badge>}
        </button>
      ))}
    </div>
  )
}

/** Segmented control: switching between views of the same data. */
export function Segmented<K extends string>({
  items,
  value,
  onChange,
}: {
  items: { key: K; label: ReactNode }[]
  value: K
  onChange: (key: K) => void
}) {
  return (
    <div className="segmented" role="group">
      {items.map((t) => (
        <button key={t.key} type="button" aria-pressed={t.key === value} onClick={() => onChange(t.key)}>
          {t.label}
        </button>
      ))}
    </div>
  )
}

export function Badge({ tone, children }: { tone?: 'accent' | 'success' | 'danger' | 'warning'; children: ReactNode }) {
  return <span className={cx('badge', tone && `badge--${tone}`)}>{children}</span>
}

/** Page toolbar: title (and filters) on the left, actions on the right. */
/** Title bar of the table below it: search on the far left, buttons on the right.
 *  The page name lives in the top bar and is never repeated here. */
export function Toolbar({ children }: { children?: ReactNode }) {
  return <div className="toolbar">{children}</div>
}

export function Card({ title, actions, children }: { title?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      {title !== undefined && (
        <header className="card__head">
          <span className="card__title">{title}</span>
          {actions}
        </header>
      )}
      <div className="card__body">{children}</div>
    </section>
  )
}

export function Stat({ label, value, unit }: { label: string; value: ReactNode; unit?: string }) {
  return (
    <div className="stat">
      <span className="stat__label">{label}</span>
      <span className="stat__value">
        {value}
        {unit && <span className="stat__unit">{unit}</span>}
      </span>
    </div>
  )
}

// Open dialogs, innermost last: Escape closes only the top one.
const modalStack: symbol[] = []

/**
 * Dialog. Closes on Escape and the close button. Clicking the backdrop closes it only with
 * `closeOnBackdrop` (small create / rename prompts), so a stray click never loses work.
 */
export function Modal({
  title,
  actions,
  footer,
  size,
  closeOnBackdrop = false,
  onClose,
  children,
}: {
  title: ReactNode
  actions?: ReactNode
  footer?: ReactNode
  /** sm: prompts and confirms; md (default): forms; lg: viewers and editors; xl: near full screen. */
  size?: 'sm' | 'md' | 'lg' | 'xl'
  closeOnBackdrop?: boolean
  onClose: () => void
  children: ReactNode
}) {
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })
  useEffect(() => {
    const id = Symbol('modal')
    modalStack.push(id)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && modalStack[modalStack.length - 1] === id) closeRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      modalStack.splice(modalStack.indexOf(id), 1)
    }
  }, [])
  return (
    <div
      className="modal-backdrop"
      onMouseDown={closeOnBackdrop ? (e) => e.target === e.currentTarget && onClose() : undefined}
    >
      <div role="dialog" aria-modal="true" className={cx('modal', size === 'lg' && 'modal--lg', size === 'xl' && 'modal--xl', size === 'sm' && 'modal--sm')}>
        <header className="modal__head">
          <h2 className="modal__title">{title}</h2>
          {actions}
          <Button variant="ghost" size="sm" icon={<X />} label="Close" onClick={onClose} />
        </header>
        <div className="modal__body">{children}</div>
        {footer && <footer className="modal__foot">{footer}</footer>}
      </div>
    </div>
  )
}

export function SearchInput({
  value,
  onChange,
  placeholder = 'Search',
  label,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  /** Accessible name; defaults to the placeholder. */
  label?: string
}) {
  return (
    <label className="search">
      <SearchIcon />
      <input className="input" type="search" aria-label={label ?? placeholder} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </label>
  )
}

export const Spinner = () => <div className="spinner" role="status" aria-label="Loading" />

export const Empty = ({ children }: { children: ReactNode }) => <div className="empty">{children}</div>

/** On/off switch (a button with role="switch"). */
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean
  onChange: (on: boolean) => void
  /** Accessible name. */
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      className="switch"
      disabled={disabled}
      onClick={() => onChange(!checked)}
    />
  )
}

/** Empty, error or not-found state for a whole view: icon, title, one line of text, actions. */
export function EmptyState({
  icon,
  title,
  text,
  tone,
  children,
}: {
  icon?: ReactNode
  title: ReactNode
  text?: ReactNode
  tone?: 'error'
  children?: ReactNode
}) {
  return (
    <div className={cx('empty-state', tone === 'error' && 'empty-state--error')} role={tone === 'error' ? 'alert' : undefined}>
      {icon && <div className="empty-state__icon">{icon}</div>}
      <h2 className="empty-state__title">{title}</h2>
      {text && <p className="empty-state__text">{text}</p>}
      {children && <div className="empty-state__actions">{children}</div>}
    </div>
  )
}
