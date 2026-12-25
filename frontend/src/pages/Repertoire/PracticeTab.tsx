// Practice today: moves due for review (spaced repetition) with a rating per move, and the
// "haven't danced in a while" prompts. Reloaded every time the tab is opened, as before.
import { useEffect, useRef } from 'react'
import { Badge, Button, Card, Spinner, toast } from '../../ui'
import { errorMessage, RATINGS, reviewMove, STATUS_TONE, useDue, useRefresh, type Rating } from './api'

export function PracticeTab({ active }: { active: boolean }) {
  const due = useDue()
  const refresh = useRefresh()
  const { refetch } = due
  // The tab mounts on first open (which fetches); every later visit refetches
  const seen = useRef(false)
  useEffect(() => {
    if (!active) return
    if (seen.current) void refetch()
    seen.current = true
  }, [active, refetch])

  async function rate(id: number, r: Rating) {
    try {
      await reviewMove(id, r)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save the rating', detail: errorMessage(e) })
    }
  }

  const d = due.data
  return (
    <div className="rep-page">
      <p className="rep-intro">
        PASO schedules each move for review using spaced repetition: rate how a move felt and it comes back sooner or later.
        Practise it (on your own or with a partner), then rate it.
      </p>
      <Card title="Due for practice" actions={d?.streak_days ? <span className="rep-muted">{d.streak_days}-day streak</span> : undefined}>
        {due.isPending ? (
          <Spinner />
        ) : due.isError ? (
          <p className="rep-empty">{errorMessage(due.error)}</p>
        ) : d && d.due.length ? (
          d.due.map((m) => (
            <div key={m.id} className="rep-card">
              <div className="rep-row">
                <b>{m.name}</b>
                <Badge tone={STATUS_TONE[m.status]}>{m.status}</Badge>
                <span className="rep-spacer" />
                {RATINGS.map((r) => (
                  <Button key={r} size="sm" variant={r === 'good' ? 'primary' : 'secondary'} onClick={() => rate(m.id, r)}>
                    {r}
                  </Button>
                ))}
              </div>
              {!!m.points?.length && <p className="rep-muted">Focus: {m.points[0]}</p>}
            </div>
          ))
        ) : (
          <p className="rep-empty">Nothing due. Nice work. Add moves from “Browse moves” to build your practice list.</p>
        )}
      </Card>
      <Card title="Haven't danced in a while">
        {d && d.neglected.length ? (
          <ul className="rep-list">
            {d.neglected.map((n) => (
              <li key={n.id}>{n.message}</li>
            ))}
          </ul>
        ) : d ? (
          <p className="rep-empty">Nothing neglected.</p>
        ) : null}
      </Card>
    </div>
  )
}
