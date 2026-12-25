// My Progress: skill scores over time from the user's analysed videos, a practice log with a
// 12-week heatmap, goals per skill, and which dancer is "you" in each tracked video.
// Scores are estimates with stated formulas; compare yourself with your own earlier sessions.
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, X } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { Badge, Button, Card, ConfirmDialog, EmptyState, Spinner, Stat, Tabs } from '../../ui'
import {
  addGoal,
  deleteGoal,
  deletePractice,
  errorMessage,
  logPractice,
  progressKey,
  setDancer,
  setGoalStatus,
  SKILL_LABELS,
  syncVideos,
  useLibrary,
  useOverview,
  usePractice,
  useTrackedVideos,
  type Direction,
  type Goal,
  type Overview,
  type Role,
} from './api'
import { PracticeHeatmap, TrendChart } from './Charts'
import '../Pulse/feature.css'
import './progress.css'

type Tab = 'overview' | 'practice' | 'goals' | 'videos'

const ROLE_KEY = 'pasoRole'
const readRole = (): Role => {
  try {
    const v = localStorage.getItem(ROLE_KEY)
    return v === 'lead' || v === 'follow' ? v : ''
  } catch {
    return ''
  }
}

const DIR: Record<Direction, ReactNode> = {
  up: <Badge tone="success">↑ improving</Badge>,
  down: <Badge tone="danger">↓ dropping</Badge>,
  steady: <Badge>→ steady</Badge>,
}

const studioHref = (id: number) => `/files?open=${id}`
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export default function ProgressPage() {
  const [tab, setTab] = useState<Tab>('overview')
  const [role, setRoleState] = useState<Role>(readRole)
  const overview = useOverview(role)

  function setRole(v: Role) {
    setRoleState(v)
    try {
      localStorage.setItem(ROLE_KEY, v)
    } catch {
      /* storage blocked */
    }
  }

  return (
    <>
      <TopbarSlot>
        <Tabs
          flush
          value={tab}
          onChange={setTab}
          items={[
            { key: 'overview', label: 'Overview' },
            { key: 'practice', label: 'Practice log' },
            { key: 'goals', label: 'Goals' },
            { key: 'videos', label: 'Videos' },
          ]}
        />
      </TopbarSlot>
      {tab === 'overview' && <OverviewPanel role={role} setRole={setRole} overview={overview} />}
      {tab === 'practice' && <PracticePanel />}
      {tab === 'goals' && <GoalsPanel overview={overview.data} />}
      {tab === 'videos' && <VideosPanel role={role} />}
    </>
  )
}

// ── Overview ─────────────────────────────────────────────────────────────────

function OverviewPanel({
  role,
  setRole,
  overview,
}: {
  role: Role
  setRole: (r: Role) => void
  overview: ReturnType<typeof useOverview>
}) {
  const qc = useQueryClient()
  const [syncing, setSyncing] = useState(false)
  const [syncMsg, setSyncMsg] = useState('')
  const [pickedSkill, setPickedSkill] = useState('')
  const chartRef = useRef<HTMLDivElement>(null)

  async function sync() {
    setSyncing(true)
    setSyncMsg('Measuring your analysed videos (up to 30 at a time; each can take a few seconds)…')
    try {
      const d = await syncVideos()
      setSyncMsg(
        `${d.videos_with_pose} analysed videos: ${d.captured.length} measured now, ${d.up_to_date} already up to date` +
          (d.failed.length ? `, ${d.failed.length} could not be measured` : '') +
          (d.remaining ? `, ${d.remaining} left (press again)` : '') +
          '.',
      )
      qc.invalidateQueries({ queryKey: progressKey })
    } catch (e) {
      setSyncMsg(errorMessage(e) || 'Sync failed.')
    } finally {
      setSyncing(false)
    }
  }

  const data = overview.data
  const skill = data ? (data.skills.find((s) => s.key === pickedSkill) ?? data.skills.find((s) => s.trend.n) ?? data.skills[0]) : undefined

  function pick(k: string) {
    setPickedSkill(k)
    chartRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  return (
    <div className="fx-page">
      <div className="fx-row">
        <p className="fx-intro fx-spacer">
          Your skills over time, measured from your analysed videos (and their songs, once Musicality has analysed them). Scores are{' '}
          <Badge tone="warning">estimates</Badge> with stated formulas (hover a bar). Compare yourself with your own earlier sessions.
        </p>
        <label className="fx-row fx-small">
          I dance as
          <select className="input" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="">dancer 1 (default)</option>
            <option value="lead">lead</option>
            <option value="follow">follow</option>
          </select>
        </label>
        <Button variant="primary" size="sm" onClick={sync} disabled={syncing}>
          Sync my videos
        </Button>
      </div>
      {syncMsg && <div className="fx-muted">{syncMsg}</div>}

      {overview.isPending ? (
        <Spinner />
      ) : overview.isError ? (
        <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load your progress" text={errorMessage(overview.error)} />
      ) : (
        <>
          <div className="fx-stats">
            <Stat label="videos tracked" value={data!.videos_tracked} />
            <Stat label="latest overall" value={data!.latest?.profile.overall ?? '–'} />
            <Stat label="day streak" value={data!.practice.streak_days} />
            <Stat label="minutes this week" value={data!.practice.this_week_minutes} />
            <Stat label="active goals" value={data!.goals.filter((g) => g.computed_status === 'active').length} />
          </div>
          <div className="fx-grid-2">
            <LatestCard data={data!} />
            <Card
              title="Trend"
              actions={
                <select
                  className="input fx-input-sm fx-push"
                  aria-label="Skill"
                  value={skill?.key ?? ''}
                  onChange={(e) => setPickedSkill(e.target.value)}
                >
                  {data!.skills.map((s) => (
                    <option key={s.key} value={s.key}>
                      {s.label}
                    </option>
                  ))}
                </select>
              }
            >
              {skill && (
                <>
                  <TrendChart points={skill.series} ref={chartRef} />
                  <div className="fx-small">
                    {skill.trend.n === 0 ? null : skill.trend.n < 2 ? (
                      'One video so far: the trend appears after your next analysed video.'
                    ) : (
                      <>
                        From {skill.trend.first} to {skill.trend.latest} over {skill.trend.n} videos (
                        {(skill.trend.per_30_days ?? 0) > 0 ? '+' : ''}
                        {skill.trend.per_30_days ?? 0} per 30 days). {skill.trend.direction ? DIR[skill.trend.direction] : null}
                      </>
                    )}
                  </div>
                </>
              )}
            </Card>
          </div>
          <section>
            <h3 className="prog-section-title">All skills</h3>
            <div className="table-wrap">
              <table className="table table--clickable">
                <thead>
                  <tr>
                    <th>Skill</th>
                    <th className="num">Videos</th>
                    <th className="num">First</th>
                    <th className="num">Latest</th>
                    <th className="num">Best</th>
                    <th className="num">Per 30 days</th>
                    <th>Direction</th>
                  </tr>
                </thead>
                <tbody>
                  {data!.skills.map((s) => (
                    <tr key={s.key} onClick={() => pick(s.key)}>
                      <td>{s.label}</td>
                      <td className="num">{s.trend.n}</td>
                      <td className="num">{s.trend.first ?? '–'}</td>
                      <td className="num">{s.trend.latest ?? '–'}</td>
                      <td className="num">{s.trend.best ?? '–'}</td>
                      <td className="num">{s.trend.per_30_days ?? '–'}</td>
                      <td>{s.trend.direction ? DIR[s.trend.direction] : <span className="fx-muted">needs 2+ videos</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  )
}

function LatestCard({ data }: { data: Overview }) {
  const lt = data.latest
  if (!lt)
    return (
      <Card title="Latest profile">
        <div className="fx-empty">
          No analysed videos tracked yet. Analyse a video in Studio (and its song in Musicality), then press <b>Sync my videos</b>.
        </div>
      </Card>
    )
  const label = (k: string) => data.skills.find((x) => x.key === k)?.label ?? k
  return (
    <Card
      title={
        <>
          Latest: {lt.title || `video #${lt.video_id}`} <Badge tone="warning">estimate</Badge>
        </>
      }
    >
      {Object.entries(lt.profile.skills).map(([k, s]) =>
        !s.available ? (
          <div key={k} className="fx-meter">
            <span className="fx-meter__label">{label(k)}</span>
            <span className="fx-muted">{s.basis}</span>
          </div>
        ) : (
          <div
            key={k}
            className="fx-meter"
            title={
              s.basis +
              (s.value != null ? ` · measured: ${Array.isArray(s.value) ? s.value.join(', ') : s.value} ${s.unit || ''}` : '')
            }
          >
            <span className="fx-meter__label">{label(k)}</span>
            <div className="fx-bar">
              <span style={{ width: `${s.score ?? 0}%` }} />
            </div>
            <b className="fx-meter__value">{Math.round(s.score ?? 0)}</b>
            {s.reliability && s.reliability !== 'ok' && <Badge tone="warning">{s.reliability}</Badge>}
          </div>
        ),
      )}
      <p className="fx-muted prog-note">
        {lt.profile.note} <Link to={studioHref(lt.video_id)}>Open the video</Link>
      </p>
    </Card>
  )
}

// ── Practice log ─────────────────────────────────────────────────────────────

function PracticePanel() {
  const qc = useQueryClient()
  const practice = usePractice(true)
  const library = useLibrary(true)
  const [form, setForm] = useState({ practiced_on: today(), minutes: '30', focus: '', video_id: '', notes: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmId, setConfirmId] = useState<number | null>(null)
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))

  async function save() {
    setBusy(true)
    try {
      await logPractice({
        practiced_on: form.practiced_on,
        minutes: Number(form.minutes),
        focus: form.focus,
        notes: form.notes,
        video_id: form.video_id || null,
      })
      setMsg('Saved.')
      setForm((f) => ({ ...f, notes: '' }))
      qc.invalidateQueries({ queryKey: progressKey })
    } catch (e) {
      setMsg(errorMessage(e) || 'Could not save.')
    } finally {
      setBusy(false)
    }
  }

  const st = practice.data?.stats
  return (
    <div className="fx-page">
      {practice.isError && (
        <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load the practice log" text={errorMessage(practice.error)} />
      )}
      {st && (
        <>
          <div className="fx-stats">
            <Stat label="day streak" value={st.streak_days} />
            <Stat label="minutes this week" value={st.this_week_minutes} />
            <Stat label="days practised" value={st.days_practised} />
            <Stat label="hours total" value={Math.round((st.total_minutes / 60) * 10) / 10} />
          </div>
          <Card title="Last 12 weeks" actions={<span className="fx-muted fx-push">minutes per day</span>}>
            <PracticeHeatmap days={st.heatmap} />
          </Card>
        </>
      )}
      <Card title="Log practice" actions={<span className="fx-muted fx-push">{msg}</span>}>
        <div className="fx-form">
          <label className="field">
            <span>Date</span>
            <input className="input" type="date" value={form.practiced_on} onChange={set('practiced_on')} />
          </label>
          <label className="field">
            <span>Minutes</span>
            <input className="input" type="number" min={1} max={600} value={form.minutes} onChange={set('minutes')} />
          </label>
          <label className="field">
            <span>Focus</span>
            <select className="input" value={form.focus} onChange={set('focus')}>
              <option value="">General</option>
              {SKILL_LABELS.map(([k, v]) => (
                <option key={k} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Video (optional)</span>
            <select className="input" value={form.video_id} onChange={set('video_id')}>
              <option value="">None</option>
              {(library.data?.videos ?? []).map((v) => (
                <option key={v.id} value={v.id}>
                  #{v.id} {v.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field fx-wide">
            <span>Notes</span>
            <textarea className="input fx-textarea" maxLength={2000} value={form.notes} onChange={set('notes')} />
          </label>
        </div>
        <div className="fx-form-actions">
          <Button variant="primary" size="sm" onClick={save} disabled={busy}>
            Save
          </Button>
        </div>
      </Card>
      <section>
        <h3 className="prog-section-title">History</h3>
        {practice.isPending ? (
          <Spinner />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th className="num">Minutes</th>
                  <th>Focus</th>
                  <th>Notes</th>
                  <th>Video</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {practice.data?.sessions.length ? (
                  practice.data.sessions.map((s) => (
                    <tr key={s.id}>
                      <td className="nowrap">{s.practiced_on}</td>
                      <td className="num">{s.minutes}</td>
                      <td>{s.focus || ''}</td>
                      <td>{s.notes || ''}</td>
                      <td>{s.video_id ? <Link to={studioHref(s.video_id)}>#{s.video_id}</Link> : ''}</td>
                      <td className="num">
                        <Button variant="ghost" size="sm" icon={<X />} label="Delete entry" onClick={() => setConfirmId(s.id)} />
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={6} className="fx-empty">
                      Nothing logged yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {confirmId !== null && (
        <ConfirmDialog
          title="Delete practice entry"
          message="Delete this practice entry?"
          onConfirm={async () => {
            await deletePractice(confirmId)
            qc.invalidateQueries({ queryKey: progressKey })
          }}
          onClose={() => setConfirmId(null)}
        />
      )}
    </div>
  )
}

// ── Goals ────────────────────────────────────────────────────────────────────

const GOAL_STATUS: Record<string, ReactNode> = {
  achieved: <Badge tone="success">achieved</Badge>,
  overdue: <Badge tone="danger">overdue</Badge>,
  dropped: <Badge>dropped</Badge>,
}

function GoalsPanel({ overview }: { overview: Overview | undefined }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({ skill_key: SKILL_LABELS[0][0], target: '70', deadline: '', note: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmGoal, setConfirmGoal] = useState<Goal | null>(null)
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const refresh = () => qc.invalidateQueries({ queryKey: progressKey })

  async function add() {
    setBusy(true)
    try {
      await addGoal({ skill_key: form.skill_key, target: Number(form.target), deadline: form.deadline || null, note: form.note })
      setMsg('Added.')
      refresh()
    } catch (e) {
      setMsg(errorMessage(e) || 'Could not add.')
    } finally {
      setBusy(false)
    }
  }

  async function toggle(g: Goal) {
    try {
      await setGoalStatus(g.id, g.status === 'dropped' ? 'active' : 'dropped')
    } catch (e) {
      setMsg(errorMessage(e))
    }
    refresh()
  }

  return (
    <div className="fx-page">
      <Card title="New goal" actions={<span className="fx-muted fx-push">{msg}</span>}>
        <div className="fx-form">
          <label className="field">
            <span>Skill</span>
            <select className="input" value={form.skill_key} onChange={set('skill_key')}>
              {SKILL_LABELS.map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Target score (1–100)</span>
            <input className="input" type="number" min={1} max={100} value={form.target} onChange={set('target')} />
          </label>
          <label className="field">
            <span>By (optional)</span>
            <input className="input" type="date" value={form.deadline} onChange={set('deadline')} />
          </label>
          <label className="field">
            <span>Note</span>
            <input className="input" type="text" maxLength={500} value={form.note} onChange={set('note')} />
          </label>
        </div>
        <div className="fx-form-actions">
          <Button variant="primary" size="sm" onClick={add} disabled={busy}>
            Add goal
          </Button>
        </div>
      </Card>
      {!overview ? (
        <Spinner />
      ) : overview.goals.length ? (
        <div className="fx-grid">
          {overview.goals.map((g) => (
            <div key={g.id} className="fx-card">
              <h4>
                {g.skill_label} → {g.target} {GOAL_STATUS[g.computed_status]}
              </h4>
              <div className="fx-bar fx-bar--success">
                <span style={{ width: `${g.progress_pct || 0}%` }} />
              </div>
              <div className="fx-small">
                Latest {g.latest ?? '–'} · started at {g.baseline ?? '–'} · {g.progress_pct ?? 0}% of the way
                {g.deadline ? ` · by ${g.deadline}${g.days_left != null ? ` (${g.days_left} days)` : ''}` : ''}
              </div>
              {g.note && <div className="fx-muted">{g.note}</div>}
              <div className="fx-row">
                <Button size="sm" onClick={() => toggle(g)}>
                  {g.status === 'dropped' ? 'Reactivate' : 'Drop'}
                </Button>
                <Button size="sm" onClick={() => setConfirmGoal(g)}>
                  Delete
                </Button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="fx-empty">No goals yet. Pick a skill to work on and a target score.</div>
      )}
      {confirmGoal && (
        <ConfirmDialog
          title="Delete goal"
          message="Delete this goal?"
          onConfirm={async () => {
            await deleteGoal(confirmGoal.id)
            refresh()
          }}
          onClose={() => setConfirmGoal(null)}
        />
      )}
    </div>
  )
}

// ── Videos ───────────────────────────────────────────────────────────────────

function VideosPanel({ role }: { role: Role }) {
  const qc = useQueryClient()
  const videos = useTrackedVideos(role, true)

  async function pickDancer(videoId: number, dancer: number) {
    try {
      await setDancer(videoId, dancer)
    } catch {
      /* the table refresh shows the stored value */
    }
    qc.invalidateQueries({ queryKey: progressKey })
  }

  return (
    <div className="fx-page">
      <p className="fx-intro">Each analysed video contributes one point per skill. If the video has two dancers, choose which one is you.</p>
      {videos.isPending ? (
        <Spinner />
      ) : videos.isError ? (
        <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load your videos" text={errorMessage(videos.error)} />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Video</th>
                <th>Date</th>
                <th>Song analysed</th>
                <th className="num">Overall</th>
                <th>Which dancer is you</th>
              </tr>
            </thead>
            <tbody>
              {videos.data.videos.length ? (
                videos.data.videos.map((v) => (
                  <tr key={v.video_id}>
                    <td>
                      <Link to={studioHref(v.video_id)}>{v.title || `#${v.video_id}`}</Link>
                    </td>
                    <td className="nowrap">{(v.date || '').slice(0, 10)}</td>
                    <td>{v.music_used ? 'yes' : <Link to="/learn/musicality">analyse</Link>}</td>
                    <td className="num">{v.overall ?? '–'}</td>
                    <td>
                      {v.dancers > 1 ? (
                        <select
                          className="input fx-input-sm"
                          aria-label="Which dancer is you"
                          value={v.dancer}
                          onChange={(e) => pickDancer(v.video_id, Number(e.target.value))}
                        >
                          {Array.from({ length: v.dancers }, (_, i) => (
                            <option key={i} value={i}>
                              Dancer {i + 1}
                            </option>
                          ))}
                        </select>
                      ) : (
                        'Dancer 1'
                      )}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="fx-empty">
                    No tracked videos. Use Sync my videos on the Overview.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
