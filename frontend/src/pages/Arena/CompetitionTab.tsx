// Competition prep: add a competition (PASO builds a week-by-week plan to its date from the
// weakest measured skills), list competitions, and the plan: focus skills, weeks with drills,
// done ticks and a "Mock J&J round" that opens the session in practice and draws a round.
import { useState } from 'react'
import { Badge, Button, Card, Spinner } from '../../ui'
import { cx } from '../../ui/cx'
import { createSession, errorMessage, patchSession, useRefresh, usePlan, useSessions, type Plan } from './api'

export function CompetitionTab({
  planId,
  onOpenPlan,
  onDelete,
  onMock,
}: {
  planId: number | null
  onOpenPlan: (id: number) => void
  onDelete: (id: number) => void
  onMock: (id: number) => Promise<void>
}) {
  const sessions = useSessions()
  const refresh = useRefresh()
  const [name, setName] = useState('')
  const [date, setDate] = useState('')
  const [level, setLevel] = useState('intermediate')
  const [role, setRole] = useState('lead')
  const [status, setStatus] = useState('')

  const comps = (sessions.data ?? []).filter((s) => s.kind === 'competition')

  async function create() {
    setStatus('Building plan…')
    try {
      const s = await createSession({
        kind: 'competition',
        competition_name: name,
        title: name || 'Competition prep',
        competition_date: date,
        level,
        role,
      })
      setStatus('')
      await refresh()
      onOpenPlan(s.id)
    } catch (e) {
      setStatus(errorMessage(e))
    }
  }

  return (
    <div className="arena-page">
      <p className="arena-intro">
        Add a competition and PASO builds a week-by-week plan to the date: themes from your weakest measured skills (from your most recent
        analysed video), drills from the PASO library and scheduled mock J&amp;J rounds.
      </p>
      <Card title="Add a competition" actions={status ? <span className="arena-muted">{status}</span> : undefined}>
        <form
          className="arena-row"
          onSubmit={(e) => {
            e.preventDefault()
            void create()
          }}
        >
          <input className="input" placeholder="Competition name" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
          <input className="input" type="date" aria-label="Competition date" value={date} onChange={(e) => setDate(e.target.value)} />
          <select className="input" aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="beginner">Beginner</option>
            <option value="improver">Improver</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
          <select className="input" aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="lead">Lead</option>
            <option value="follow">Follow</option>
            <option value="either">Either</option>
          </select>
          <Button type="submit" variant="primary" size="sm">
            Create plan
          </Button>
        </form>
      </Card>

      <div className="arena-grid-2">
        <Card title="Competitions">
          {sessions.isPending ? (
            <Spinner />
          ) : comps.length ? (
            comps.map((s) => (
              <div
                key={s.id}
                role="button"
                tabIndex={0}
                className={cx('arena-card', 'arena-card--pick', planId === s.id && 'arena-card--selected')}
                onClick={() => onOpenPlan(s.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onOpenPlan(s.id)
                  }
                }}
              >
                <div className="arena-row">
                  <b>{s.competition_name || s.title}</b>
                  <span className="arena-muted">
                    {s.competition_date || ''} · {s.level || ''} · {s.role || ''}
                  </span>
                  <span className="arena-spacer" />
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={(e) => {
                      e.stopPropagation()
                      onDelete(s.id)
                    }}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            ))
          ) : (
            <div className="arena-empty">No competitions yet.</div>
          )}
        </Card>
        <PlanCard planId={planId} onMock={onMock} />
      </div>
    </div>
  )
}

function PlanCard({ planId, onMock }: { planId: number | null; onMock: (id: number) => Promise<void> }) {
  const plan = usePlan(planId)
  const [busy, setBusy] = useState('')
  const p = plan.data

  async function markWeek(id: number, p: Plan, idx: number, on: boolean) {
    const done = new Set(p.weeks.filter((w) => w.done).map((w) => w.index))
    if (on) done.add(idx)
    else done.delete(idx)
    try {
      await patchSession(id, { plan_done: [...done] })
    } finally {
      await plan.refetch()
    }
  }

  async function refocus(id: number) {
    setBusy('Reading your latest analysis…')
    try {
      await patchSession(id, { refresh_focus: true })
    } finally {
      await plan.refetch()
      setBusy('')
    }
  }

  const title = planId !== null && p ? p.competition_name || 'Plan' : 'Plan'
  const countdown = p && !p.error ? (p.days_left === 0 ? 'Today!' : `${p.days_left} day(s) to go`) : ''

  return (
    <Card title={title} actions={countdown ? <Badge tone="accent">{countdown}</Badge> : undefined}>
      {planId === null ? (
        <div className="arena-empty">Pick a competition.</div>
      ) : busy ? (
        <div className="arena-muted">{busy}</div>
      ) : plan.isPending ? (
        <div className="arena-muted">Loading…</div>
      ) : plan.isError ? (
        <div className="arena-empty">{errorMessage(plan.error)}</div>
      ) : p?.error ? (
        <div className="arena-empty">{p.error}</div>
      ) : p ? (
        <>
          <p className="arena-p arena-small arena-row">
            Focus:{' '}
            {p.focus_skills.map((s) => (
              <span key={s} className="arena-chip">
                {s.replace('_', ' ')}
              </span>
            ))}
            <Button size="sm" onClick={() => refocus(planId)}>
              Refresh from my latest video
            </Button>
          </p>
          <div className="arena-bar arena-bar--success">
            <span style={{ width: `${Math.round(p.progress * 100)}%` }} />
          </div>
          <p className="arena-p arena-muted">{Math.round(p.progress * 100)}% of weeks done</p>
          {p.weeks.map((w) => (
            <div key={w.index} className="arena-card">
              <div className="arena-row">
                <b>Week {w.index + 1}</b>
                <span className="arena-muted">
                  {w.start} → {w.end}
                </span>
                <span className="arena-spacer" />
                <label className="arena-check">
                  <input type="checkbox" checked={w.done} onChange={(e) => markWeek(planId, p, w.index, e.target.checked)} /> done
                </label>
              </div>
              <div>{w.title}</div>
              <div className="arena-small">
                {w.drills.length ? (
                  w.drills.map((d, i) => (
                    <span key={i}>
                      {i > 0 && ' · '}
                      <b title={d.summary}>{d.title}</b>
                    </span>
                  ))
                ) : (
                  <span className="arena-muted">No drill found</span>
                )}
              </div>
              <div className="arena-muted">
                {w.goal} · about {w.practice_minutes} min practice
              </div>
              <div>
                <Button size="sm" onClick={() => onMock(planId)}>
                  Mock J&amp;J round
                </Button>
              </div>
            </div>
          ))}
          <p className="arena-p arena-muted">
            <span className="arena-estimate">estimate</span> {p.note}
          </p>
        </>
      ) : null}
    </Card>
  )
}
