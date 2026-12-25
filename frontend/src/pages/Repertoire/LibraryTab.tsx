// Library tab: stats, the user's moves (filter by status and family), adding a custom move and
// the move detail (notes, status, practice rating, tagged moments).
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, ConfirmDialog, Spinner, Stat, toast } from '../../ui'
import {
  addMove,
  deleteInstance,
  deleteMove,
  editMove,
  errorMessage,
  nice,
  RATINGS,
  reviewMove,
  span,
  STATUS_TONE,
  STATUSES,
  useMoves,
  useRefresh,
  useStats,
  useVideos,
  videoTitle,
  type Move,
  type Rating,
  type Status,
} from './api'

export function LibraryTab() {
  const moves = useMoves()
  const lib = useMemo(() => moves.data ?? [], [moves.data])
  const refresh = useRefresh()
  const [status, setStatus] = useState('')
  const [family, setFamily] = useState('')
  const [customName, setCustomName] = useState('')
  const [customStyle, setCustomStyle] = useState('')
  const [openId, setOpenId] = useState<number | null>(null)

  const families = useMemo(() => [...new Set(lib.map((m) => m.family))].sort(), [lib])
  const familyFilter = families.includes(family) ? family : ''
  const rows = lib.filter((m) => (!status || m.status === status) && (!familyFilter || m.family === familyFilter))
  const open = lib.find((m) => m.id === openId) ?? null

  async function addCustom() {
    const name = customName.trim()
    if (!name) return
    try {
      await addMove({ name, style: customStyle.trim() || null })
      setCustomName('')
      setCustomStyle('')
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not add the move', detail: errorMessage(e) })
    }
  }

  async function practised(id: number) {
    try {
      await reviewMove(id, 'good')
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save the practice', detail: errorMessage(e) })
    }
  }

  return (
    <div className="rep-page">
      <p className="rep-intro">
        Every move you know or are learning, with notes, practice history and the moments in your videos where you dance it.
      </p>
      <StatsStrip />

      <Card
        title="My moves"
        actions={
          <div className="rep-row">
            <select className="input rep-select" aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              <option value="learning">Learning</option>
              <option value="comfortable">Comfortable</option>
              <option value="mastered">Mastered</option>
            </select>
            <select className="input rep-select" aria-label="Family" value={familyFilter} onChange={(e) => setFamily(e.target.value)}>
              <option value="">All families</option>
              {families.map((f) => (
                <option key={f} value={f}>
                  {nice(f)}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <form
          className="rep-row"
          onSubmit={(e) => {
            e.preventDefault()
            void addCustom()
          }}
        >
          <input
            className="input rep-wide"
            placeholder="Add a custom move (e.g. Teacher's combo #3)"
            maxLength={120}
            value={customName}
            onChange={(e) => setCustomName(e.target.value)}
          />
          <input className="input" placeholder="Style (optional)" maxLength={60} value={customStyle} onChange={(e) => setCustomStyle(e.target.value)} />
          <Button type="submit" variant="primary" size="sm">
            Add
          </Button>
        </form>
        <div style={{ marginTop: 'var(--sp-3)' }}>
          {moves.isPending ? (
            <Spinner />
          ) : moves.isError ? (
            <p className="rep-empty">{errorMessage(moves.error)}</p>
          ) : !lib.length ? (
            <p className="rep-empty">Your library is empty. Add moves from “Browse moves”, or tag a move in a video.</p>
          ) : (
            <div className="table-wrap">
              <table className="table rep-table">
                <thead>
                  <tr>
                    <th>Move</th>
                    <th>Family</th>
                    <th>Status</th>
                    <th>Practised</th>
                    <th>Next review</th>
                    <th>Tags</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((m) => (
                    <tr key={m.id} onClick={() => setOpenId(m.id)}>
                      <td className="rep-name">
                        {m.name}
                        {m.custom && <Badge>custom</Badge>}
                      </td>
                      <td>{nice(m.family)}</td>
                      <td>
                        <Badge tone={STATUS_TONE[m.status]}>{m.status}</Badge>
                      </td>
                      <td>{m.practice_count || 0}×</td>
                      <td>{m.due ? <Badge tone="accent">due</Badge> : (m.next_review_at || '').slice(0, 10)}</td>
                      <td>{(m.instances || []).length}</td>
                      <td>
                        <Button
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation()
                            void practised(m.id)
                          }}
                        >
                          Practised
                        </Button>
                      </td>
                    </tr>
                  ))}
                  {!rows.length && (
                    <tr>
                      <td colSpan={7} className="rep-empty">
                        No moves match these filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>

      {open && <MoveDetail key={open.id} move={open} onClose={() => setOpenId(null)} />}
    </div>
  )
}

function StatsStrip() {
  const { data: s } = useStats()
  if (!s) return null
  const st = s.by_status || {}
  const cov = Object.entries(s.coverage_by_level || {})
    .map(([lv, c]) => `${lv} ${c.in_library}/${c.total}`)
    .join(' · ')
  return (
    <div>
      <div className="rep-stats">
        <Stat label="moves" value={s.total} />
        <Stat label="mastered" value={st.mastered || 0} />
        <Stat label="comfortable" value={st.comfortable || 0} />
        <Stat label="learning" value={st.learning || 0} />
        <Stat label="tagged moments" value={s.tagged_moments} />
        <Stat label="day practice streak" value={s.streak_days} />
      </div>
      <p className="rep-muted" style={{ margin: 'var(--sp-2) 0 0' }}>
        Catalogue coverage by level: {cov}
      </p>
    </div>
  )
}

function MoveDetail({ move: m, onClose }: { move: Move; onClose: () => void }) {
  const refresh = useRefresh()
  const videos = useVideos().data
  const [status, setStatus] = useState<Status>(m.status)
  const [notes, setNotes] = useState(m.notes || '')
  const [confirmRemove, setConfirmRemove] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ref.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  async function save() {
    try {
      await editMove(m.id, { status, notes })
      await refresh()
      toast('Saved')
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save', detail: errorMessage(e) })
    }
  }

  async function rate(r: Rating) {
    try {
      await reviewMove(m.id, r)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save the rating', detail: errorMessage(e) })
    }
  }

  async function removeInstance(id: number) {
    try {
      await deleteInstance(id)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not remove the tag', detail: errorMessage(e) })
    }
  }

  const inst = m.instances || []
  return (
    <div ref={ref}>
      <Card
        title={m.name}
        actions={
          <Button size="sm" onClick={onClose}>
            Close
          </Button>
        }
      >
        <div className="rep-text">
          {m.summary && <p>{m.summary}</p>}
          {!!m.points?.length && (
            <>
              <h4 className="rep-h4">Key points</h4>
              <ul className="rep-list">
                {m.points.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            </>
          )}
          {!!m.drills?.length && (
            <>
              <h4 className="rep-h4">Drills</h4>
              <ul className="rep-list">
                {m.drills.map((d, i) => (
                  <li key={i}>{d.title}</li>
                ))}
              </ul>
            </>
          )}
        </div>
        <label className="field rep-field">
          Status
          <select className="input rep-select" value={status} onChange={(e) => setStatus(e.target.value as Status)}>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="field rep-field">
          Notes
          <textarea className="input rep-textarea" rows={3} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <div className="rep-row">
          <Button variant="primary" size="sm" onClick={save}>
            Save
          </Button>
          <span className="rep-muted">Rate a practice:</span>
          {RATINGS.map((r) => (
            <Button key={r} size="sm" onClick={() => rate(r)}>
              {r}
            </Button>
          ))}
          <span className="rep-spacer" />
          <Button size="sm" onClick={() => setConfirmRemove(true)}>
            Remove from library
          </Button>
        </div>
        <p className="rep-muted">
          Practised {m.practice_count || 0}× · next review {(m.next_review_at || 'now').slice(0, 10)} · interval {m.interval_days} days
        </p>
        <h4 className="rep-h4">In your videos</h4>
        {inst.length ? (
          <ul className="rep-list">
            {inst.map((i) => (
              <li key={i.id}>
                <Link to={i.studio_url}>
                  {videoTitle(videos, i.video_id)} · {span(i.start_sec, i.end_sec)}
                </Link>{' '}
                {i.source === 'suggested' && <Badge>confirmed suggestion</Badge>}
                <Button size="sm" onClick={() => removeInstance(i.id)}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="rep-empty">Not tagged in any video yet. Use “Tag videos” or the Tag move button in Studio.</p>
        )}
      </Card>
      {confirmRemove && (
        <ConfirmDialog
          title="Remove from library"
          message="Remove this move from your library? Its tags and practice history are removed too."
          confirmLabel="Remove"
          onClose={() => setConfirmRemove(false)}
          onConfirm={async () => {
            await deleteMove(m.id)
            onClose()
            await refresh()
          }}
        />
      )}
    </div>
  )
}
