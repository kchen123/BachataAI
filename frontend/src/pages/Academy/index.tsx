// PASO Academy: courses → course outline → lesson with drills. Drills can be practised to the
// rhythm trainer and submitted as a video; PASO grades the measurable criteria from the pose
// analysis and the song's beat grid, the rest the dancer confirms (recorded as self-reported).
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { Metronome } from '../../lib/pasoAudio'
import { Badge, Button, Card, ConfirmDialog, EmptyState, Spinner, Tabs, toast } from '../../ui'
import {
  AcademyError,
  completeLesson,
  coursesKey,
  enrol,
  errorMessage,
  getCourse,
  getKbEntry,
  getLesson,
  getLibrary,
  selfCheck,
  submitAttempt,
  useCourses,
  type CourseState,
  type Criterion,
  type Drill,
  type DrillResult,
  type KbEntry,
  type Lesson,
  type LibraryVideo,
} from './api'
import '../Pulse/feature.css'
import './academy.css'

type Tab = 'courses' | 'course' | 'lesson'
type Tone = 'accent' | 'success' | 'danger' | 'warning' | undefined

const TONE: Record<string, Tone> = {
  passed: 'success', self_reported: 'accent', attempted: 'warning', not_started: undefined, not_passed: 'danger', incomplete: 'warning',
  pass: 'success', fail: 'danger', needs_pose: 'warning', needs_music: 'warning', unavailable: undefined, self_check: 'accent',
}
const LABEL: Record<string, string> = {
  passed: 'passed', self_reported: 'self-reported', attempted: 'attempted', not_started: 'not started', not_passed: 'not passed',
  incomplete: 'incomplete', pass: 'pass', fail: 'not yet', needs_pose: 'needs pose', needs_music: 'needs song analysis',
  unavailable: 'not measurable', self_check: 'self-check',
}
const Pill = ({ s }: { s: string }) => <Badge tone={TONE[s]}>{LABEL[s] || s}</Badge>

export default function AcademyPage() {
  const qc = useQueryClient()
  const courses = useCourses()
  const [tab, setTabState] = useState<Tab>('courses')
  const [courseKey, setCourseKey] = useState<string | null>(null)
  const [state, setState] = useState<CourseState | null>(null)
  const [lesson, setLesson] = useState<Lesson | null>(null)
  const [lessonMsg, setLessonMsg] = useState('')
  const [drillMsg, setDrillMsg] = useState<Record<string, string>>({})
  const [videos, setVideos] = useState<LibraryVideo[] | null>(null)

  // Rhythm trainer: one metronome for the page; `metroDrill` is the drill it is playing for
  const metro = useRef<Metronome | null>(null)
  const [metroDrill, setMetroDrill] = useState<string | null>(null)
  const [beat, setBeat] = useState('')
  const stopMetro = () => {
    if (metro.current?.running) metro.current.stop()
    setMetroDrill(null)
    setBeat('')
  }
  useEffect(() => () => metro.current?.stop(), [])

  const refreshCourses = () => qc.invalidateQueries({ queryKey: coursesKey })

  function setTab(t: Tab) {
    if (t !== 'lesson') stopMetro()
    setTabState(t)
  }

  async function openCourse(key: string) {
    try {
      const st = await getCourse(key)
      setCourseKey(key)
      setState(st)
      if (key !== courseKey) setLesson(null)
      setTab('course')
    } catch (e) {
      toast({ title: 'Could not open the course', detail: errorMessage(e), tone: 'error' })
    }
  }

  async function doEnrol() {
    if (!courseKey) return
    try {
      setState(await enrol(courseKey))
      refreshCourses()
    } catch (e) {
      toast({ title: 'Could not enrol', detail: errorMessage(e), tone: 'error' })
    }
  }

  /** Load (or reload) a lesson. Returns false if it could not be opened. */
  async function openLesson(key: string, course = courseKey): Promise<boolean> {
    if (!course) return false
    let L: Lesson
    try {
      L = await getLesson(course, key)
    } catch (e) {
      toast({ title: 'Could not open the lesson', detail: errorMessage(e), tone: 'error' })
      return false
    }
    if (lesson?.key !== key) {
      setLessonMsg('')
      setDrillMsg({})
      stopMetro()
    }
    setLesson(L)
    setTabState('lesson')
    if (!videos) {
      try {
        setVideos((await getLibrary()).videos)
      } catch {
        setVideos([])
      }
    }
    return true
  }

  async function afterDrill(progress: CourseState, drillKey: string, message: string) {
    setState(progress)
    if (lesson) await openLesson(lesson.key)
    setDrillMsg((m) => ({ ...m, [drillKey]: message }))
    refreshCourses()
  }

  async function complete() {
    if (!courseKey || !lesson) return
    try {
      const st = await completeLesson(courseKey, lesson.key)
      setState(st)
      refreshCourses()
      await openLesson(lesson.key)
      setLessonMsg(st.complete ? 'Course complete. Well done!' : 'Lesson completed. The next lesson is unlocked.')
    } catch (e) {
      const miss = e instanceof AcademyError && Array.isArray(e.data.missing_drills) ? (e.data.missing_drills as string[]) : []
      setLessonMsg(errorMessage(e) + (miss.length ? `: ${miss.join(', ')}` : ''))
    }
  }

  function toggleMetro(drillKey: string, bpm: number, mode: 'rhythm' | 'click') {
    const wasThis = metroDrill === drillKey
    stopMetro()
    if (wasThis) return
    metro.current = metro.current ?? new Metronome()
    metro.current.onBeat = ({ count, silent }) => setBeat(silent ? 'break' : `count ${count}`)
    try {
      metro.current.start({ bpm: Math.max(80, Math.min(170, bpm || 120)), mode })
      setMetroDrill(drillKey)
    } catch (e) {
      toast({ title: 'Could not start the trainer', detail: errorMessage(e), tone: 'error' })
    }
  }

  const tabs: { key: Tab; label: string }[] = [
    { key: 'courses', label: 'Courses' },
    ...(state ? [{ key: 'course' as Tab, label: 'Course' }] : []),
    ...(lesson ? [{ key: 'lesson' as Tab, label: 'Lesson' }] : []),
  ]

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={tab} onChange={setTab} items={tabs} />
      </TopbarSlot>

      {tab === 'courses' && (
        <div className="fx-page">
          <p className="fx-intro">
            Structured courses with drills you can practise to the rhythm trainer and submit as a video. PASO grades the measurable
            criteria from your pose analysis and the song's beat grid; the rest you confirm yourself. All measurements are{' '}
            <Badge tone="warning">estimates</Badge> from 2D video.
          </p>
          {courses.isPending ? (
            <Spinner />
          ) : courses.isError ? (
            <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load the courses" text={errorMessage(courses.error)} />
          ) : courses.data.courses.length ? (
            <div className="fx-grid">
              {courses.data.courses.map((c) => (
                <button key={c.key} type="button" className="fx-card" onClick={() => openCourse(c.key)}>
                  <div className="fx-row">
                    <b className="fx-spacer">{c.title}</b>
                    {c.level && <Badge tone="accent">{c.level}</Badge>}
                  </div>
                  <span className="fx-muted">{c.summary}</span>
                  <span className="fx-small">
                    {c.modules} modules · {c.lessons} lessons · {c.drills} drills
                  </span>
                  <span className="fx-row">
                    <span className="fx-bar fx-bar--success">
                      <span style={{ width: `${c.percent}%` }} />
                    </span>
                    <span className="fx-small">
                      {c.enrolled ? `${c.percent}%` : 'not enrolled'}
                      {c.complete ? ' · complete' : ''}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <div className="fx-empty">No courses.</div>
          )}
        </div>
      )}

      {tab === 'course' && state && <CoursePanel state={state} onEnrol={doEnrol} onLesson={(k) => openLesson(k)} />}

      {tab === 'lesson' && lesson && courseKey && (
        <LessonPanel
          lesson={lesson}
          courseKey={courseKey}
          videos={videos}
          message={lessonMsg}
          drillMsg={drillMsg}
          setDrillMsg={(k, m) => setDrillMsg((cur) => ({ ...cur, [k]: m }))}
          onBack={() => setTab('course')}
          onComplete={complete}
          onAfterDrill={afterDrill}
          metroDrill={metroDrill}
          beat={beat}
          onToggleMetro={toggleMetro}
        />
      )}
    </>
  )
}

// ── Course outline ───────────────────────────────────────────────────────────

function CoursePanel({ state: st, onEnrol, onLesson }: { state: CourseState; onEnrol: () => void; onLesson: (key: string) => void }) {
  return (
    <div className="fx-page">
      <div className="fx-row">
        <h3 className="fx-h3 fx-spacer">{st.course.title}</h3>
        {!st.enrolled && (
          <Button variant="primary" size="sm" onClick={onEnrol}>
            Enrol
          </Button>
        )}
      </div>
      <p className="fx-intro">{st.course.summary}</p>
      <div className="fx-row">
        <div className="fx-bar fx-bar--success">
          <span style={{ width: `${st.percent}%` }} />
        </div>
        <span className="fx-small">
          {st.completed_lessons}/{st.total_lessons} lessons · {st.percent}%
        </span>
      </div>
      {st.modules.map((m) => (
        <Card key={m.key ?? m.title} title={m.title} actions={<span className="fx-small fx-push">{m.completed}/{m.total}</span>}>
          <div className="table-wrap acad-table">
            <table className="table">
              <tbody>
                {m.lessons.map((l) => (
                  <tr key={l.key} className={l.unlocked ? 'fx-clickable' : 'acad-locked'} onClick={l.unlocked ? () => onLesson(l.key) : undefined}>
                    <td>
                      {l.index + 1}. {l.title}
                    </td>
                    <td>
                      <span className="fx-row">
                        {l.drills.map((d) => (
                          <span key={d.key ?? d.title} className="acad-drill-tag">
                            {d.title} <Pill s={d.status} />
                          </span>
                        ))}
                      </span>
                    </td>
                    <td className="num">
                      {l.completed ? (
                        <Badge tone="success">completed</Badge>
                      ) : l.unlocked ? (
                        l.started ? (
                          <Badge tone="warning">in progress</Badge>
                        ) : (
                          <Badge tone="accent">open</Badge>
                        )
                      ) : (
                        <Badge>locked</Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ))}
    </div>
  )
}

// ── Lesson ───────────────────────────────────────────────────────────────────

const topicLabel = (k: string) => (k.startsWith('error.') ? 'Mistake: ' : '') + k.split('.').slice(1).join('.').replace(/_/g, ' ')

function LessonPanel({
  lesson: L,
  courseKey,
  videos,
  message,
  drillMsg,
  setDrillMsg,
  onBack,
  onComplete,
  onAfterDrill,
  metroDrill,
  beat,
  onToggleMetro,
}: {
  lesson: Lesson
  courseKey: string
  videos: LibraryVideo[] | null
  message: string
  drillMsg: Record<string, string>
  setDrillMsg: (drillKey: string, message: string) => void
  onBack: () => void
  onComplete: () => void
  onAfterDrill: (progress: CourseState, drillKey: string, message: string) => Promise<void>
  metroDrill: string | null
  beat: string
  onToggleMetro: (drillKey: string, bpm: number, mode: 'rhythm' | 'click') => void
}) {
  const [kb, setKb] = useState<{ key: string; entry?: KbEntry; error?: string } | null>(null)
  const [kbFor, setKbFor] = useState(L.key)
  if (kbFor !== L.key) {
    setKbFor(L.key)
    setKb(null)
  }

  async function showKb(key: string) {
    try {
      const { entry } = await getKbEntry(key)
      setKb({ key, entry })
    } catch (e) {
      setKb({ key, error: errorMessage(e) })
    }
  }

  return (
    <div className="fx-page">
      <div className="fx-row">
        <div className="fx-spacer">
          <div className="fx-muted">{L.module_title}</div>
          <h3 className="fx-h3 acad-lesson-title">{L.title}</h3>
        </div>
        <Button size="sm" onClick={onBack}>
          Back to course
        </Button>
        <Button variant="primary" size="sm" onClick={onComplete} disabled={L.completed}>
          {L.completed ? 'Completed' : 'Complete lesson'}
        </Button>
      </div>
      {message && <div className="fx-muted">{message}</div>}
      <div className="fx-grid-2">
        <Card title="Lesson">
          <div className="fx-body">
            <h4 className="fx-h4 acad-first">Objectives</h4>
            <ul>
              {L.objectives.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
            <p>{L.explanation}</p>
            <h4 className="fx-h4">Key points</h4>
            <ul>
              {L.key_points.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
          </div>
        </Card>
        <Card title="Knowledge">
          <div className="fx-chips">
            {[...L.knowledge, ...L.mistakes].map((k) => (
              <button
                key={k}
                type="button"
                className={k.startsWith('error.') ? 'fx-chip fx-chip--danger' : 'fx-chip'}
                aria-pressed={kb?.key === k}
                onClick={() => showKb(k)}
              >
                {topicLabel(k)}
              </button>
            ))}
          </div>
          <div className="fx-body acad-kb">
            {!kb ? (
              <div className="fx-muted">Pick a topic for the knowledge-base entry.</div>
            ) : kb.error ? (
              <div className="fx-muted">{kb.error}</div>
            ) : (
              kb.entry && (
                <>
                  <b>{kb.entry.title}</b> <Badge>{kb.entry.category}</Badge>
                  <p className="fx-muted">{kb.entry.summary}</p>
                  <ul>
                    {(kb.entry.points || []).map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </>
              )
            )}
          </div>
        </Card>
      </div>
      {L.drills.map((d) => (
        <DrillCard
          key={`${L.key}/${d.key}`}
          drill={d}
          courseKey={courseKey}
          lessonKey={L.key}
          videos={videos}
          message={drillMsg[d.key] ?? ''}
          setMessage={(m) => setDrillMsg(d.key, m)}
          onAfter={(progress, msg) => onAfterDrill(progress, d.key, msg)}
          onKb={showKb}
          playing={metroDrill === d.key}
          beat={metroDrill === d.key ? beat : ''}
          onToggleMetro={(bpm, mode) => onToggleMetro(d.key, bpm, mode)}
        />
      ))}
    </div>
  )
}

function CriteriaTable({ criteria }: { criteria: Criterion[] }) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Criterion</th>
            <th>Measured</th>
            <th>Target</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {criteria.map((c, i) => {
            const unit = c.unit || ''
            const target =
              c.source === 'self'
                ? 'you confirm'
                : c.op === 'between' && Array.isArray(c.target)
                  ? `${c.target[0]}–${c.target[1]} ${unit}`
                  : `${c.op ?? ''} ${c.target ?? ''} ${unit}`
            return (
              <tr key={`${c.label}-${i}`}>
                <td>{c.label}</td>
                <td>
                  {c.value == null ? (
                    '–'
                  ) : (
                    <>
                      {c.value} {unit}
                      {c.estimate && (
                        <>
                          {' '}
                          <Badge tone="warning">est.</Badge>
                        </>
                      )}
                    </>
                  )}
                </td>
                <td>{target}</td>
                <td>{c.status ? <Pill s={c.status} /> : null}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function ResultView({ r }: { r: DrillResult }) {
  const vid = r.video_id
  const links: ReactNode[] = []
  if ((r.needs || []).includes('needs_pose'))
    links.push(
      <Link key="pose" to={`/files?open=${vid}`}>
        Analyse pose in Studio
      </Link>,
    )
  if ((r.needs || []).includes('needs_music'))
    links.push(
      <Link key="music" to={`/learn/musicality?video=${vid}`}>
        Analyse the song in Musicality
      </Link>,
    )
  if (vid)
    links.push(
      <Link key="review" to={`/files?open=${vid}`}>
        Review in Studio
      </Link>,
    )
  return (
    <>
      <div className="fx-row">
        <b>Last attempt</b> <Pill s={r.status} />
        <span className="fx-small">
          {links.map((l, i) => (
            <span key={i}>
              {i > 0 && ' · '}
              {l}
            </span>
          ))}
        </span>
      </div>
      <CriteriaTable criteria={r.criteria} />
      {r.feedback && <p className="fx-muted">{r.feedback}</p>}
    </>
  )
}

function DrillCard({
  drill: d,
  courseKey,
  lessonKey,
  videos,
  message,
  setMessage,
  onAfter,
  onKb,
  playing,
  beat,
  onToggleMetro,
}: {
  drill: Drill
  courseKey: string
  lessonKey: string
  videos: LibraryVideo[] | null
  message: string
  setMessage: (m: string) => void
  onAfter: (progress: CourseState, message: string) => Promise<void>
  onKb: (key: string) => void
  playing: boolean
  beat: string
  onToggleMetro: (bpm: number, mode: 'rhythm' | 'click') => void
}) {
  const [bpm, setBpm] = useState(String(d.bpm || 120))
  const [mode, setMode] = useState<'rhythm' | 'click'>('rhythm')
  const [videoId, setVideoId] = useState('')
  const [dancer, setDancer] = useState('0')
  const [confirming, setConfirming] = useState(false)
  const list = videos ?? []
  // Like a plain <select>, the first video is chosen until the user picks another
  const chosen = videoId || (list[0] ? String(list[0].id) : '')
  const last = d.last_attempt?.result

  async function submit() {
    if (!chosen) {
      setMessage('Upload a video first.')
      return
    }
    setMessage('Grading…')
    try {
      const r = await submitAttempt(courseKey, lessonKey, d.key, { video_id: Number(chosen), dancer: Number(dancer) })
      await onAfter(r.progress, `Result: ${LABEL[r.result.status] || r.result.status}`)
    } catch (e) {
      setMessage(errorMessage(e))
    }
  }

  async function confirmSelfCheck() {
    try {
      const r = await selfCheck(courseKey, lessonKey, d.key)
      await onAfter(r.progress, 'Recorded as self-reported.')
    } catch (e) {
      setMessage(errorMessage(e))
    }
  }

  return (
    <Card
      title={`Drill: ${d.title}`}
      actions={
        <span className="fx-row fx-push">
          {!d.required && d.required !== undefined && <Badge>optional</Badge>}
          <Pill s={d.status} />
          {d.attempts > 0 && <span className="fx-small">{d.attempts} attempt(s)</span>}
        </span>
      }
    >
      <div className="fx-body acad-drill">
        <p>{d.instructions}</p>
        {d.kb_drill && (
          <p className="fx-small">
            Based on{' '}
            <button type="button" className="fx-link" onClick={() => onKb(d.kb_drill!)}>
              {d.kb_drill.replace('drill.', '').replace(/_/g, ' ')}
            </button>
          </p>
        )}
        <div className="fx-row">
          <label className="fx-row fx-small">
            Practise at
            <input
              className="input fx-input-sm acad-bpm"
              type="number"
              min={80}
              max={170}
              value={bpm}
              onChange={(e) => setBpm(e.target.value)}
            />
            BPM
          </label>
          <select className="input fx-input-sm" aria-label="Trainer sound" value={mode} onChange={(e) => setMode(e.target.value as 'rhythm' | 'click')}>
            <option value="rhythm">bachata rhythm</option>
            <option value="click">click</option>
          </select>
          <Button size="sm" onClick={() => onToggleMetro(Number(bpm), mode)}>
            {playing ? 'Stop' : 'Start trainer'}
          </Button>
          <span className="fx-small acad-count">{beat}</span>
        </div>
        {last ? <ResultView r={last} /> : <CriteriaTable criteria={d.criteria} />}
        <div className="fx-form-actions">
          {d.measurable && (
            <>
              <select className="input fx-input-sm" aria-label="Video" value={chosen} onChange={(e) => setVideoId(e.target.value)}>
                {list.length ? (
                  list.map((v) => (
                    <option key={v.id} value={v.id}>
                      {(v.title || `Video ${v.id}`) + (v.has_pose ? '' : ' (no pose yet)')}
                    </option>
                  ))
                ) : (
                  <option value="">No videos yet</option>
                )}
              </select>
              <label className="fx-row fx-small">
                dancer
                <select className="input fx-input-sm" value={dancer} onChange={(e) => setDancer(e.target.value)}>
                  <option value="0">1</option>
                  <option value="1">2</option>
                </select>
              </label>
              <Button variant="primary" size="sm" onClick={submit}>
                Submit video
              </Button>
            </>
          )}
          <Button size="sm" onClick={() => setConfirming(true)} title="Recorded as self-reported, shown separately from measured passes">
            I've done this (self-check)
          </Button>
          <span className="fx-small">{message}</span>
        </div>
      </div>
      {confirming && (
        <ConfirmDialog
          title="Self-check"
          tone="primary"
          confirmLabel="Confirm"
          message={
            <>
              <p>Confirm you have done this drill:</p>
              <ul>
                {d.criteria.map((c, i) => (
                  <li key={`${c.label}-${i}`}>{c.label}</li>
                ))}
              </ul>
            </>
          }
          onConfirm={confirmSelfCheck}
          onClose={() => setConfirming(false)}
        />
      )}
    </Card>
  )
}
