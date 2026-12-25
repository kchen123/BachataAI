// Pulse: what's happening in bachata (events, songs, artists, performances, news, tips), curated
// by the PASO team as links with original summaries. Feed / Upcoming events / Saved share one list;
// Your scene summarises the songs the user analysed in Musicality; Manage feed is admin only.
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ExternalLink, Star } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useSession } from '../../api/auth'
import { TopbarSlot } from '../../layout/AppShell'
import { Badge, Button, Card, ConfirmDialog, EmptyState, SearchInput, Spinner, Stat, Tabs, toast } from '../../ui'
import {
  adminItemsKey,
  createItem,
  deleteItem,
  errorMessage,
  getDigest,
  itemsKey,
  KINDS,
  safeUrl,
  seedTips,
  setSaved,
  STATUSES,
  updateItem,
  useAdminItems,
  useItems,
  useScene,
  type Digest,
  type ItemBody,
  type PulseItem,
} from './api'
import './feature.css'

type Tab = 'feed' | 'events' | 'saved' | 'scene' | 'admin'
type BadgeTone = 'accent' | 'success' | 'danger' | 'warning' | undefined

const KIND_TONE: Record<string, BadgeTone> = {
  event: 'accent', song: 'accent', artist: 'success', performance: 'warning', news: undefined, tip: 'success',
}
const kindLabel = (k: string) => k.charAt(0).toUpperCase() + k.slice(1) + (k === 'news' ? '' : 's')

export default function PulsePage() {
  const isAdmin = !!useSession().data?.is_admin
  const [tab, setTab] = useState<Tab>('feed')
  const shownTab: Tab = tab === 'admin' && !isAdmin ? 'feed' : tab
  const listMode = shownTab === 'feed' || shownTab === 'events' || shownTab === 'saved'

  const tabs: { key: Tab; label: string }[] = [
    { key: 'feed', label: 'Feed' },
    { key: 'events', label: 'Upcoming events' },
    { key: 'saved', label: 'Saved' },
    { key: 'scene', label: 'Your scene' },
    ...(isAdmin ? [{ key: 'admin' as Tab, label: 'Manage feed' }] : []),
  ]

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={shownTab} onChange={setTab} items={tabs} />
      </TopbarSlot>
      {listMode && <FeedPanel mode={shownTab as 'feed' | 'events' | 'saved'} isAdmin={isAdmin} />}
      {shownTab === 'scene' && <ScenePanel />}
      {shownTab === 'admin' && isAdmin && <AdminPanel />}
    </>
  )
}

// ── Feed / Upcoming events / Saved ───────────────────────────────────────────

function FeedPanel({ mode, isAdmin }: { mode: 'feed' | 'events' | 'saved'; isAdmin: boolean }) {
  const qc = useQueryClient()
  const [kind, setKind] = useState('')
  const [tag, setTag] = useState('')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setQ(qInput), 250)
    return () => clearTimeout(t)
  }, [qInput])

  const items = useItems({ kind, tag, q, upcoming: mode === 'events', saved: mode === 'saved' })
  const toggleTag = (t: string) => setTag((cur) => (cur === t ? '' : t))

  async function toggleSave(i: PulseItem) {
    try {
      await setSaved(i.id, !i.saved)
    } catch (e) {
      toast({ title: 'Could not update', detail: errorMessage(e), tone: 'error' })
    }
    qc.invalidateQueries({ queryKey: itemsKey })
  }

  const empty =
    mode === 'saved'
      ? 'Nothing saved yet. Use the star on any item.'
      : mode === 'events'
        ? 'No upcoming events listed.'
        : `The feed is empty. ${isAdmin ? 'Add items in Manage feed.' : 'The PASO team adds items here.'}`

  return (
    <div className="fx-page">
      <p className="fx-intro">
        What's happening in bachata: events, songs, artists, performances and news, curated by the PASO team as links with our
        own short summaries.
      </p>
      <SearchInput value={qInput} onChange={setQInput} placeholder="Search…" />
      <div className="fx-chips" role="group" aria-label="Kind">
        <button type="button" className="fx-chip" aria-pressed={kind === ''} onClick={() => setKind('')}>
          All
        </button>
        {KINDS.map((k) => (
          <button key={k} type="button" className="fx-chip" aria-pressed={kind === k} onClick={() => setKind(k)}>
            {kindLabel(k)}
          </button>
        ))}
      </div>
      {!!items.data?.tags.length && (
        <div className="fx-chips" role="group" aria-label="Tags">
          {items.data.tags.slice(0, 20).map((t) => (
            <button key={t.tag} type="button" className="fx-chip" aria-pressed={t.tag === tag} onClick={() => toggleTag(t.tag)}>
              #{t.tag} <span className="fx-muted">{t.count}</span>
            </button>
          ))}
        </div>
      )}
      {mode === 'feed' && <DigestCard />}
      {items.isPending ? (
        <Spinner />
      ) : items.isError ? (
        <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load the feed" text={errorMessage(items.error)} />
      ) : items.data.items.length ? (
        <div className="fx-grid">
          {items.data.items.map((i) => (
            <ItemCard key={i.id} item={i} onToggleSave={() => toggleSave(i)} onTag={toggleTag} />
          ))}
        </div>
      ) : (
        <div className="fx-empty">{empty}</div>
      )}
    </div>
  )
}

function ItemCard({ item: i, onToggleSave, onTag }: { item: PulseItem; onToggleSave: () => void; onTag: (t: string) => void }) {
  const url = safeUrl(i.url)
  const meta = [
    i.event_date,
    i.location,
    i.bpm ? `${Math.round(i.bpm)} BPM` : null,
    i.source_name ? `via ${i.source_name}` : null,
  ].filter(Boolean)
  return (
    <article className="fx-card">
      <div className="fx-row">
        <Badge tone={KIND_TONE[i.kind]}>{i.kind}</Badge>
        {i.in_practice_range && (
          <span title="Within your usual practice tempo (from Your scene)">
            <Badge tone="success">in your practice range</Badge>
          </span>
        )}
        {i.source_name === 'PASO knowledge base' && <Badge>PASO tip</Badge>}
        <span className="fx-spacer" />
        <Button
          variant="ghost"
          size="sm"
          icon={<Star fill={i.saved ? 'currentColor' : 'none'} />}
          label={i.saved ? 'Unsave' : 'Save for later'}
          onClick={onToggleSave}
        />
      </div>
      <h4>
        {url ? (
          <a href={url} target="_blank" rel="noopener noreferrer nofollow">
            {i.title} <ExternalLink size={12} />
          </a>
        ) : (
          i.title
        )}
      </h4>
      {i.summary && <div className="fx-small">{i.summary}</div>}
      {meta.length > 0 && <div className="fx-muted">{meta.join(' · ')}</div>}
      {!!i.tags?.length && (
        <div className="fx-chips">
          {i.tags.map((t) => (
            <button key={t} type="button" className="fx-chip" onClick={() => onTag(t)}>
              #{t}
            </button>
          ))}
        </div>
      )}
    </article>
  )
}

function DigestCard() {
  const [digest, setDigest] = useState<{ data: Digest; polishAsked: boolean } | 'loading' | 'error'>('loading')

  async function load(polish: boolean) {
    setDigest('loading')
    try {
      setDigest({ data: await getDigest(polish), polishAsked: polish })
    } catch {
      setDigest('error')
    }
  }

  useEffect(() => {
    let live = true
    getDigest(false).then(
      (data) => live && setDigest({ data, polishAsked: false }),
      () => live && setDigest('error'),
    )
    return () => {
      live = false
    }
  }, [])

  return (
    <Card
      title="This week"
      actions={
        <Button
          size="sm"
          className="fx-push"
          title="Rewrites the digest with the AI model if one is configured; otherwise keeps this text"
          onClick={() => load(true)}
          disabled={digest === 'loading'}
        >
          Polish
        </Button>
      }
    >
      <div className="fx-body fx-pre">
        {digest === 'loading' ? (
          <span className="fx-muted">Loading…</span>
        ) : digest === 'error' ? (
          'Digest unavailable.'
        ) : (
          <>
            {digest.data.text}
            {digest.polishAsked && !digest.data.polished && (
              <>
                {'\n'}
                <span className="fx-muted">(AI polish is not configured; showing the standard digest.)</span>
              </>
            )}
            {digest.data.polished && (
              <>
                {'\n'}
                <Badge tone="warning">AI-written from the facts above</Badge>
              </>
            )}
          </>
        )}
      </div>
    </Card>
  )
}

// ── Your scene ───────────────────────────────────────────────────────────────

function ScenePanel() {
  const scene = useScene(true)
  if (scene.isPending) return <Spinner />
  if (scene.isError)
    return <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load your scene" text={errorMessage(scene.error)} />
  const s = scene.data
  const r = s.practice_range
  const mx = Math.max(1, ...s.tempo_bands.map((b) => b.count))
  return (
    <div className="fx-page">
      <p className="fx-intro">
        Your scene, from the songs you analysed on the <Link to="/learn/musicality">Musicality</Link> page.
      </p>
      <div className="fx-stats">
        <Stat label="songs analysed" value={s.songs} />
        <Stat label="median BPM" value={s.median_bpm ?? '–'} />
        <Stat label="practice range (BPM)" value={r ? `${r.low}–${r.high}` : '–'} />
        <Stat label="breaks per song" value={s.avg_breaks ?? '–'} />
      </div>
      <div className="fx-grid-2">
        <Card title="Tempo">
          {s.songs ? (
            s.tempo_bands.map((b) => (
              <div key={b.band} className="fx-meter">
                <span className="fx-meter__label">{b.band}</span>
                <div className="fx-bar">
                  <span style={{ width: `${(b.count / mx) * 100}%` }} />
                </div>
                <b className="fx-meter__value">{b.count}</b>
              </div>
            ))
          ) : (
            <div className="fx-empty">No songs analysed yet.</div>
          )}
        </Card>
        <Card title="Song structure">
          {s.sections.length ? (
            <div className="fx-body">
              {s.sections.map((x) => (
                <div key={x.kind} className="fx-row fx-small">
                  <span className="fx-spacer">{x.kind}</span>
                  <span>
                    {x.songs} song{x.songs > 1 ? 's' : ''}
                  </span>
                </div>
              ))}
              <p className="fx-small" style={{ marginTop: 'var(--sp-2)' }}>
                {s.songs_with_breaks} of {s.songs} songs have at least one break.
              </p>
            </div>
          ) : (
            <div className="fx-empty">No sections detected yet.</div>
          )}
        </Card>
      </div>
      <p className="fx-muted">{s.basis}</p>
    </div>
  )
}

// ── Manage feed (admin) ──────────────────────────────────────────────────────

const EMPTY_FORM: ItemBody = {
  kind: 'event', title: '', url: '', summary: '', tags: '', bpm: '', event_date: '', location: '', source_name: '', status: 'published',
}

function AdminPanel() {
  const qc = useQueryClient()
  const rows = useAdminItems(true)
  const [form, setForm] = useState<ItemBody>(EMPTY_FORM)
  const [editId, setEditId] = useState<number | null>(null)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState<PulseItem | null>(null)
  const formRef = useRef<HTMLDivElement>(null)

  const set = (k: keyof ItemBody) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const refresh = () => {
    qc.invalidateQueries({ queryKey: adminItemsKey })
    qc.invalidateQueries({ queryKey: itemsKey })
  }
  const resetForm = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
  }

  function edit(i: PulseItem) {
    setEditId(i.id)
    setForm({
      kind: i.kind,
      title: i.title,
      url: i.url || '',
      summary: i.summary || '',
      tags: (i.tags || []).join(', '),
      bpm: i.bpm ? String(i.bpm) : '',
      event_date: i.event_date || '',
      location: i.location || '',
      source_name: i.source_name || '',
      status: i.status,
    })
    formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  async function save() {
    setBusy(true)
    try {
      await (editId ? updateItem(editId, form) : createItem(form))
      setMsg('Saved.')
      resetForm()
      refresh()
    } catch (e) {
      setMsg(errorMessage(e) || 'Could not save.')
    } finally {
      setBusy(false)
    }
  }

  async function seed() {
    try {
      const r = await seedTips()
      setMsg(`Added ${r.added} PASO tips.`)
    } catch (e) {
      setMsg(errorMessage(e) || 'Failed.')
    }
    refresh()
  }

  return (
    <div className="fx-page">
      <div ref={formRef}>
        <Card title={editId ? `Edit item #${editId}` : 'Add item'} actions={<span className="fx-muted fx-push">{msg}</span>}>
          <p className="fx-muted" style={{ marginTop: 0 }}>
            Link to the source and write your own summary. Don't paste copied articles, lyrics or media.
          </p>
          <div className="fx-form">
            <label className="field">
              <span>Kind</span>
              <select className="input" value={form.kind} onChange={set('kind')}>
                {KINDS.map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
            </label>
            <label className="field fx-wide">
              <span>Title</span>
              <input className="input" maxLength={200} value={form.title} onChange={set('title')} />
            </label>
            <label className="field fx-wide">
              <span>Link (http/https)</span>
              <input className="input" maxLength={1000} value={form.url} onChange={set('url')} />
            </label>
            <label className="field fx-wide">
              <span>Summary (your words)</span>
              <textarea className="input fx-textarea" maxLength={1500} value={form.summary} onChange={set('summary')} />
            </label>
            <label className="field">
              <span>Tags (comma separated)</span>
              <input className="input" value={form.tags} onChange={set('tags')} />
            </label>
            <label className="field">
              <span>BPM (songs)</span>
              <input className="input" type="number" min={60} max={220} value={form.bpm} onChange={set('bpm')} />
            </label>
            <label className="field">
              <span>Event date</span>
              <input className="input" type="date" value={form.event_date} onChange={set('event_date')} />
            </label>
            <label className="field">
              <span>Location</span>
              <input className="input" maxLength={200} value={form.location} onChange={set('location')} />
            </label>
            <label className="field">
              <span>Source</span>
              <input className="input" maxLength={120} value={form.source_name} onChange={set('source_name')} />
            </label>
            <label className="field">
              <span>Status</span>
              <select className="input" value={form.status} onChange={set('status')}>
                {STATUSES.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
          </div>
          <div className="fx-form-actions">
            <Button variant="primary" size="sm" onClick={save} disabled={busy}>
              Save
            </Button>
            <Button size="sm" onClick={resetForm}>
              Clear
            </Button>
            <span className="fx-spacer" />
            <Button size="sm" onClick={seed} title="Adds tip items from PASO's own knowledge base, labelled 'PASO knowledge base'">
              Add PASO tips
            </Button>
          </div>
        </Card>
      </div>

      {rows.isPending ? (
        <Spinner />
      ) : rows.isError ? (
        <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load the items" text={errorMessage(rows.error)} />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th className="num">ID</th>
                <th>Kind</th>
                <th>Title</th>
                <th>Date</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.data.items.length ? (
                rows.data.items.map((i) => (
                  <tr key={i.id}>
                    <td className="num">{i.id}</td>
                    <td>{i.kind}</td>
                    <td>{i.title}</td>
                    <td>{i.event_date || ''}</td>
                    <td>{i.status}</td>
                    <td className="num nowrap">
                      <Button variant="ghost" size="sm" onClick={() => edit(i)}>
                        Edit
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(i)}>
                        Delete
                      </Button>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="fx-empty">
                    No items yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {confirmDelete && (
        <ConfirmDialog
          title="Delete item"
          message={`Delete "${confirmDelete.title}" for everyone?`}
          onConfirm={async () => {
            await deleteItem(confirmDelete.id)
            if (editId === confirmDelete.id) resetForm()
            refresh()
          }}
          onClose={() => setConfirmDelete(null)}
        />
      )}
    </div>
  )
}
