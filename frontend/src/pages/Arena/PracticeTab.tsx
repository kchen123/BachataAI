// Jack & Jill practice: sessions (create, pick), the rounds of the open session, the selected
// round (clock, linking the video, self scores, rubric) and consistency across scored rounds.
import { useState } from 'react'
import { Button, Card, Spinner } from '../../ui'
import { cx } from '../../ui/cx'
import { createSession, errorMessage, useRefresh, useSession, useSessions, type Selection } from './api'
import { RoundPanel } from './RoundPanel'
import { SummaryCard } from './SummaryCard'

export function PracticeTab({
  current,
  onOpen,
  onDraw,
  drawError,
  onDelete,
}: {
  current: Selection
  onOpen: (sessionId: number, runId?: number | null) => void
  onDraw: (sessionId: number) => Promise<void>
  drawError: string
  onDelete: (sessionId: number) => void
}) {
  const sessions = useSessions()
  const refresh = useRefresh()
  const [title, setTitle] = useState('')
  const [role, setRole] = useState('either')
  const [mode, setMode] = useState('auto')
  const [status, setStatus] = useState('')

  const sessionId = current?.sessionId ?? null
  const session = useSession(sessionId)
  const cur = session.data && session.data.id === sessionId ? session.data : null
  const runs = cur?.runs ?? []
  const run = (current?.runId != null ? runs.find((r) => r.id === current.runId) : undefined) ?? runs[runs.length - 1] ?? null

  async function newSession() {
    setStatus('')
    try {
      const s = await createSession({ kind: 'jnj_practice', title, role, settings: { mode } })
      await refresh()
      onOpen(s.id)
    } catch (e) {
      setStatus(errorMessage(e))
    }
  }

  const jnj = (sessions.data ?? []).filter((s) => s.kind === 'jnj_practice')
  const headerStatus = status || drawError

  return (
    <div className="arena-page">
      <p className="arena-intro">
        Practise like a Jack &amp; Jill: PASO draws a song you don't choose, a role, a spotlight challenge and a time limit. Dance, film it,
        upload it in Studio, link it here and get a judge-style <b>practice estimate</b>. Not official judging.
      </p>

      <div className="arena-grid-2">
        <Card title="Sessions" actions={headerStatus ? <span className="arena-muted">{headerStatus}</span> : undefined}>
          <form
            className="arena-row"
            onSubmit={(e) => {
              e.preventDefault()
              void newSession()
            }}
          >
            <input className="input" placeholder="Session title (optional)" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
            <select className="input" aria-label="Role" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="either">Role: draw it</option>
              <option value="lead">Lead</option>
              <option value="follow">Follow</option>
            </select>
            <select className="input" aria-label="Music" value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="auto">Music: my songs, else rhythm</option>
              <option value="songs">My analysed songs</option>
              <option value="rhythm">PASO rhythm</option>
            </select>
            <Button type="submit" variant="primary" size="sm">
              New session
            </Button>
          </form>
          <div className="arena-list">
            {sessions.isPending ? (
              <Spinner />
            ) : sessions.isError ? (
              <div className="arena-empty">{errorMessage(sessions.error)}</div>
            ) : jnj.length ? (
              jnj.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={cx('arena-card', 'arena-card--pick', sessionId === s.id && 'arena-card--selected')}
                  onClick={() => onOpen(s.id)}
                >
                  <b>{s.title}</b>{' '}
                  <span className="arena-muted">
                    {s.runs} round(s), {s.scored_runs} scored · {s.role || 'either'} · {s.settings?.mode || 'auto'}
                  </span>
                </button>
              ))
            ) : (
              <div className="arena-empty">No sessions yet.</div>
            )}
          </div>
        </Card>

        <Card
          title={cur ? cur.title : 'No session selected'}
          actions={
            cur ? (
              <Button variant="primary" size="sm" onClick={() => onDraw(cur.id)}>
                Draw next round
              </Button>
            ) : undefined
          }
        >
          {!sessionId ? (
            <div className="arena-empty">Create or pick a session, then draw a round.</div>
          ) : !cur ? (
            session.isError ? <div className="arena-empty">{errorMessage(session.error)}</div> : <Spinner />
          ) : (
            <>
              {runs.length ? (
                <div className="table-wrap">
                  <table className="table table--clickable">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>Music</th>
                        <th>Challenge</th>
                        <th>Role</th>
                        <th>Score</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runs.map((r) => (
                        <tr key={r.id} className={cx(run?.id === r.id && 'arena-row--selected')} onClick={() => onOpen(cur.id, r.id)}>
                          <td>{r.round_no}</td>
                          <td>{r.song?.title}</td>
                          <td>{r.challenge?.text}</td>
                          <td>{r.challenge?.role}</td>
                          <td>{r.total_score != null ? <b>{r.total_score}</b> : <span className="arena-muted">–</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="arena-empty">No rounds yet: draw one.</div>
              )}
              <div className="arena-row" style={{ marginTop: 'var(--sp-2)' }}>
                <span className="arena-spacer" />
                <Button variant="danger" size="sm" onClick={() => onDelete(cur.id)}>
                  Delete session
                </Button>
              </div>
            </>
          )}
        </Card>
      </div>

      {cur && run && <RoundPanel key={run.id} run={run} onScored={(id) => onOpen(cur.id, id)} />}
      {cur && <SummaryCard sessionId={cur.id} />}
    </div>
  )
}
