// Testing: the movement-intelligence lab (admin only). Try the engine on synthetic dancers with
// known answers, or on an authorised real clip's pose file (analysed in memory; the optional local
// video plays in the browser only and is never uploaded). Real clips can be annotated by hand
// (S step, T tap, R turn start/end, Space play) and scored against the annotations.
// Nothing here touches production storage or the database.
// URL options: ?autodemo=1&scenario=single_turn&t=4.6&overlays=feet,hip
import { Download, Pause, Play, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Button, Card, Segmented } from '../../ui'
import {
  analyseImport,
  downloadJson,
  errorMessage,
  getScenarios,
  runDemo as postDemo,
  saveBenchmarkClip,
  type Accuracy,
  type ClipMeta,
  type DemoParams,
  type Pose,
  type Scenario,
  type StepAcc,
} from './api'
import { useWidth } from './canvas'
import { EventList, MovementGraph, MovementSummary, Readout, TruthStrip } from './MovementPanel'
import {
  annotationsToTruth,
  availableMetrics,
  cssVar,
  dancerColorVar,
  dancerName,
  fmtTime,
  hasAnnotations,
  plottedDancers,
  visibleEvents,
  type Analysis,
  type AnnDancer,
  type Annotations,
  type TruthEvent,
} from './movement'
import { Stage, type Overlays } from './Stage'
import './testing.css'

type Mode = 'demo' | 'import'

type Lab = {
  pose: Pose
  analysis: Analysis
  llm: unknown
  synthetic: boolean
  aspect: number
  duration: number
}

type AccuracyView = { acc: Accuracy; note: string; title: string } | 'hint' | null

const DEFAULT_PARAMS = { bpm: '130', noise_px: '1.5', missing: '0', follow_delay: '0', height_ratio: '0.93' }

const EVENT_FILTERS: [string, string][] = [
  ['all', 'All'], ['step', 'Steps'], ['tap', 'Taps'], ['pivot', 'Pivots'], ['turn', 'Turns'], ['pause', 'Pauses'], ['segment_boundary', 'Segments'],
]

const emptyAnn = (): Annotations => ({ dancers: [] })

/** Duration and size of a local video file (read in the browser, never uploaded). */
function probeVideo(url: string): Promise<{ duration: number; width: number; height: number }> {
  return new Promise((resolve) => {
    const v = document.createElement('video')
    v.preload = 'metadata'
    const done = () => resolve({ duration: v.duration, width: v.videoWidth, height: v.videoHeight })
    v.onloadedmetadata = done
    v.onerror = done
    v.src = url
  })
}

export default function TestingPage() {
  const [search] = useSearchParams()
  const [mode, setMode] = useState<Mode>('demo')

  // Synthetic demo controls
  const [scenarios, setScenarios] = useState<Scenario[]>([])
  const [scenario, setScenario] = useState('')
  const [params, setParams] = useState(DEFAULT_PARAMS)
  const [occlusion, setOcclusion] = useState(false)
  const setParam = (k: keyof typeof DEFAULT_PARAMS) => (e: { target: { value: string } }) => setParams((p) => ({ ...p, [k]: e.target.value }))

  // Real clip import controls
  const poseFileRef = useRef<HTMLInputElement>(null)
  const videoFileRef = useRef<HTMLInputElement>(null)
  const [aspectInput, setAspectInput] = useState('')
  const [authorised, setAuthorised] = useState(false)
  const [impStatus, setImpStatus] = useState('')
  const [rawPose, setRawPose] = useState<Pose | null>(null)

  // Loaded clip and playback
  const [lab, setLab] = useState<Lab | null>(null)
  const [banner, setBanner] = useState('')
  const [groundTruth, setGroundTruth] = useState<TruthEvent[]>([])
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const tRef = useRef(0)
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [rate, setRate] = useState('1')

  // Movement panel
  const [overlays, setOverlays] = useState<Overlays>({ feet: false, hip: false, events: true })
  const [showTruth, setShowTruth] = useState(true)
  const [dancerSel, setDancerSel] = useState('')
  const [metricSel, setMetricSel] = useState('activity')
  const [eventFilter, setEventFilter] = useState('all')
  const [status, setStatus] = useState('')
  const [accuracy, setAccuracy] = useState<AccuracyView>(null)

  // Annotations
  const [ann, setAnn] = useState<Annotations>(emptyAnn)
  const [annDancer, setAnnDancer] = useState('0')
  const [turnDir, setTurnDir] = useState('right')
  const [turnRot, setTurnRot] = useState('360')
  const [turnStart, setTurnStart] = useState<number | null>(null)
  const [annName, setAnnName] = useState('')
  const [annDesc, setAnnDesc] = useState('')
  const [annStatus, setAnnStatus] = useState('')

  const analysis = lab?.analysis ?? null
  const duration = lab?.duration || 1
  const realClip = !!lab && !lab.synthetic
  const truth = useMemo(() => (realClip ? annotationsToTruth(ann) : groundTruth), [realClip, ann, groundTruth])

  // ── clock ─────────────────────────────────────────────────────────────────
  const getTime = useCallback(() => (videoUrl && videoRef.current ? videoRef.current.currentTime : tRef.current), [videoUrl])

  const seek = useCallback(
    (t: number) => {
      const d = lab?.duration || 1
      const c = Math.max(0, Math.min(d, t))
      if (videoUrl && videoRef.current) videoRef.current.currentTime = c
      else tRef.current = c
      setTime(c)
    },
    [lab, videoUrl],
  )

  useEffect(() => {
    if (!playing) return
    let raf = 0
    let last: number | null = null
    const tick = (now: number) => {
      if (!(videoUrl && videoRef.current)) {
        if (last !== null) tRef.current += ((now - last) / 1000) * Number(rate)
        if (tRef.current >= duration) tRef.current = 0
      }
      last = now
      setTime(getTime())
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, rate, duration, videoUrl, getTime])

  useEffect(() => {
    if (videoRef.current) videoRef.current.playbackRate = Number(rate)
  }, [rate, videoUrl])

  function toggle() {
    if (!analysis) return
    const next = !playing
    setPlaying(next)
    const v = videoUrl ? videoRef.current : null
    if (v) {
      if (next) v.play().catch(() => setPlaying(false))
      else v.pause()
    }
  }

  // Revoke the local video URL when replaced or on leaving the page
  useEffect(() => () => {
    if (videoUrl) URL.revokeObjectURL(videoUrl)
  }, [videoUrl])

  function clearVideo() {
    videoRef.current?.pause()
    setVideoUrl(null)
  }

  function loadIntoLab(pose: Pose, a: Analysis, aspect: number, synthetic: boolean, llm: unknown, videoDuration?: number) {
    const ts = (pose.frames || []).map((f) => f.timestamp_sec)
    const dur = videoDuration && Number.isFinite(videoDuration) ? videoDuration : ts.length ? ts[ts.length - 1] : 1
    setLab({ pose, analysis: a, llm, synthetic, aspect: aspect || 16 / 9, duration: dur })
    setPlaying(false)
    tRef.current = 0
    setTime(0)
    if (videoRef.current) videoRef.current.currentTime = 0
    const flags = (a.quality?.flags || []).filter((f) => f !== 'no_foot_landmarks_heel_toe')
    setStatus(flags.length ? `Data notes: ${flags.map((f) => f.replace(/_/g, ' ')).join('; ')}` : '')
  }

  // ── synthetic demo ────────────────────────────────────────────────────────
  async function runDemo(scenarioId = scenario) {
    setStatus('Generating synthetic dancers and analysing…')
    const body: DemoParams = {
      bpm: Number(params.bpm),
      noise_px: Number(params.noise_px),
      missing: Number(params.missing),
      follow_delay: Number(params.follow_delay),
      height_ratio: Number(params.height_ratio),
      occlusion,
    }
    try {
      const d = await postDemo(scenarioId, body)
      clearVideo()
      loadIntoLab(d.pose, d.analysis, d.aspect, true, d.llm)
      setGroundTruth(d.ground_truth.events)
      setBanner(`${d.label} — scenario: ${d.scenario_name}, ${d.params.bpm} BPM.`)
      setAccuracy({ acc: d.ground_truth.accuracy, note: d.ground_truth.note, title: 'Detected vs synthetic ground truth' })
      return true
    } catch (e) {
      setStatus(`Demo failed: ${errorMessage(e)}`)
      return false
    }
  }

  // Scenario list, then the optional ?autodemo run
  const autoRan = useRef(false)
  useEffect(() => {
    let live = true
    getScenarios()
      .then(async (d) => {
        if (!live) return
        setScenarios(d.scenarios)
        const wanted = search.get('scenario')
        const first = wanted && d.scenarios.some((s) => s.id === wanted) ? wanted : (d.scenarios[0]?.id ?? '')
        setScenario(first)
        if (!search.get('autodemo') || autoRan.current) return
        autoRan.current = true
        if (!(await runDemo(first)) || !live) return
        const ov = (search.get('overlays') || '').split(',').filter(Boolean)
        const truthOn = ov.includes('truth')
        setOverlays((o) => ({ feet: o.feet || ov.includes('feet'), hip: o.hip || ov.includes('hip'), events: o.events || ov.includes('events') }))
        if (truthOn) setShowTruth(true)
        const t = parseFloat(search.get('t') || '')
        if (Number.isFinite(t)) {
          tRef.current = t
          setTime(t)
        }
      })
      .catch(() => {
        /* scenarios unavailable: the select stays empty */
      })
    return () => {
      live = false
    }
    // runs once on mount; later URL changes don't re-run the demo
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ── real clip import ──────────────────────────────────────────────────────
  async function runImport(rescoreOnly = false) {
    if (!authorised) {
      setImpStatus('Please confirm you are authorised to use this footage.')
      return
    }
    let pose = rawPose
    let annotations = ann
    let videoDuration: number | undefined = lab && !lab.synthetic && videoUrl ? lab.duration : undefined
    let aspectText = aspectInput
    if (!rescoreOnly) {
      const pf = poseFileRef.current?.files?.[0]
      if (!pf) {
        setImpStatus('Choose a pose JSON file.')
        return
      }
      try {
        pose = JSON.parse(await pf.text()) as Pose
      } catch {
        setImpStatus('That file is not valid JSON.')
        return
      }
      setRawPose(pose)
      annotations = emptyAnn()
      setAnn(annotations)
      setTurnStart(null)
      clearVideo()
      videoDuration = undefined
      const vf = videoFileRef.current?.files?.[0]
      if (vf) {
        const url = URL.createObjectURL(vf)
        const meta = await probeVideo(url)
        setVideoUrl(url)
        videoDuration = meta.duration
        if (meta.width && meta.height) {
          aspectText = (meta.width / meta.height).toFixed(4)
          setAspectInput(aspectText)
        }
      }
    }
    if (!pose) {
      setImpStatus('Analyse a pose file first.')
      return
    }
    setImpStatus('Analysing…')
    const aspect = parseFloat(aspectText) || null
    const keepTime = getTime()
    let d
    try {
      d = await analyseImport({ pose, aspect, annotations: hasAnnotations(annotations) ? annotations : null })
    } catch (e) {
      setImpStatus(errorMessage(e) || 'Analysis failed.')
      return
    }
    setImpStatus(aspect ? '' : 'Aspect ratio unknown — angles may be distorted; add the video or enter the aspect.')
    loadIntoLab(pose, d.analysis, aspect || 16 / 9, false, d.llm, videoDuration)
    setBanner('')
    setAccuracy(
      d.accuracy_vs_annotations ? { acc: d.accuracy_vs_annotations, note: d.accuracy_note || '', title: 'Detected vs your annotations' } : 'hint',
    )
    if (Number(annDancer) >= d.analysis.dancers.length) setAnnDancer('0')
    if (rescoreOnly) {
      tRef.current = keepTime
      setTime(keepTime)
      if (videoRef.current) videoRef.current.currentTime = keepTime
    }
    setMode('import')
  }

  // ── annotations ───────────────────────────────────────────────────────────
  const canAnnotate = !!lab && !lab.synthetic
  const annIndex = Number(annDancer) || 0
  function updateAnnDancer(fn: (d: AnnDancer) => AnnDancer) {
    setAnn((cur) => {
      const dancers = [...cur.dancers]
      while (dancers.length <= annIndex) dancers.push({ steps: [], taps: [], turns: [] })
      dancers[annIndex] = fn(dancers[annIndex])
      return { dancers }
    })
  }

  function annotate(kind: 'steps' | 'taps') {
    if (!canAnnotate) return
    const now = +getTime().toFixed(3)
    updateAnnDancer((d) => ({ ...d, [kind]: [...d[kind], now].sort((a, b) => a - b) }))
  }

  function annotateTurn() {
    if (!canAnnotate) return
    const now = +getTime().toFixed(3)
    if (turnStart === null) {
      setTurnStart(now)
      return
    }
    const [a, b] = [Math.min(turnStart, now), Math.max(turnStart, now)]
    updateAnnDancer((d) => ({ ...d, turns: [...d.turns, { t: a, t_end: b, direction: turnDir, rotation_deg: Number(turnRot) }] }))
    setTurnStart(null)
  }

  function removeAnnotation(di: number, kind: keyof AnnDancer, i: number) {
    setAnn((cur) => ({
      dancers: cur.dancers.map((d, j) => (j === di ? { ...d, [kind]: (d[kind] as unknown[]).filter((_, k) => k !== i) } : d)),
    }))
  }

  const annRows = useMemo(() => {
    const rows: { t: number; key: string; time: string; dancer: number; what: string; remove: () => void }[] = []
    ann.dancers.forEach((d, di) => {
      if (!d) return
      ;(['steps', 'taps'] as const).forEach((kind) =>
        d[kind].forEach((t, i) =>
          rows.push({ t, key: `${di}-${kind}-${i}`, time: fmtTime(t), dancer: di, what: kind.slice(0, -1), remove: () => removeAnnotation(di, kind, i) }),
        ),
      )
      d.turns.forEach((x, i) =>
        rows.push({
          t: x.t,
          key: `${di}-turns-${i}`,
          time: `${fmtTime(x.t)}–${fmtTime(x.t_end)}`,
          dancer: di,
          what: `turn ${x.direction} ${x.rotation_deg}°`,
          remove: () => removeAnnotation(di, 'turns', i),
        }),
      )
    })
    return rows.sort((a, b) => a.t - b.t)
  }, [ann])

  function buildMeta(): ClipMeta {
    return {
      authorised,
      aspect: parseFloat(aspectInput) || null,
      description: annDesc || '',
      source: 'Testing page import',
      annotations: hasAnnotations(ann) ? ann : undefined,
    }
  }

  async function saveClip() {
    try {
      const d = await saveBenchmarkClip({ name: annName.trim(), pose: rawPose, meta: buildMeta() })
      setAnnStatus(`Saved: ${d.saved.join(', ')}`)
    } catch (e) {
      setAnnStatus(errorMessage(e) || 'Save failed.')
    }
  }

  function exportAnalysis(llm: boolean) {
    if (!lab) return
    downloadJson(
      llm ? lab.llm : lab.analysis,
      `${lab.synthetic ? 'paso_movement_synthetic_' : 'paso_movement_import_'}${llm ? 'llm' : 'full'}.json`,
    )
  }

  // Keyboard: S step, T tap, R turn start/end, Space play (real clips in import mode)
  const keys = useRef({ annotate, annotateTurn, toggle, active: false })
  useEffect(() => {
    keys.current = { annotate, annotateTurn, toggle, active: mode === 'import' && canAnnotate }
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = keys.current
      if (!k.active) return
      const tag = (document.activeElement as HTMLElement | null)?.tagName ?? ''
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(tag)) return
      const key = e.key.toLowerCase()
      if (key === 's') k.annotate('steps')
      else if (key === 't') k.annotate('taps')
      else if (key === 'r') k.annotateTurn()
      else if (key === ' ') {
        e.preventDefault()
        k.toggle()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  // ── movement panel derived state ──────────────────────────────────────────
  const dancerOptions = useMemo(() => {
    if (!analysis) return []
    const opts = analysis.dancers.map((d) => ({ value: String(d.index), label: dancerName(d) }))
    return analysis.dancers.length > 1 ? [{ value: 'both', label: 'Both' }, ...opts] : opts
  }, [analysis])
  const dancer = dancerOptions.some((o) => o.value === dancerSel) ? dancerSel : (dancerOptions[0]?.value ?? '')
  const metricGroups = useMemo(() => (analysis ? availableMetrics(analysis) : []), [analysis])
  const allMetrics = metricGroups.flatMap(([, items]) => items.map(([k]) => k))
  const metric = allMetrics.includes(metricSel) ? metricSel : allMetrics.includes('activity') ? 'activity' : (allMetrics[0] ?? 'activity')
  const plots = useMemo(() => (analysis ? plottedDancers(analysis, dancer, metric) : []), [analysis, dancer, metric])
  const events = useMemo(() => (analysis ? visibleEvents(analysis, plots, metric) : []), [analysis, plots, metric])

  const graphWrap = useRef<HTMLDivElement>(null)
  const graphWidth = useWidth(graphWrap)

  const num = (k: keyof typeof DEFAULT_PARAMS, label: string, title: string, min: number, max: number, step: number) => (
    <label className="tst-ctl" title={title}>
      {label}
      <input className="input tst-sm tst-num" type="number" min={min} max={max} step={step} value={params[k]} onChange={setParam(k)} />
    </label>
  )

  return (
    <div className="tst-page">
      <p className="tst-intro">
        Movement intelligence lab. Try the engine on <b>synthetic</b> dancers with known answers, or on an <b>authorised</b> real clip's
        pose file. Nothing here touches production storage or the database.
      </p>

      <Card>
        <div className="tst-stack">
          <Segmented
            value={mode}
            onChange={setMode}
            items={[
              { key: 'demo', label: 'Synthetic demo' },
              { key: 'import', label: 'Real clip (import)' },
            ]}
          />

          {mode === 'demo' ? (
            <div className="tst-controls">
              <select className="input tst-sm" title="Scenario" aria-label="Scenario" value={scenario} onChange={(e) => setScenario(e.target.value)}>
                {scenarios.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              {num('bpm', 'BPM', 'Music tempo', 80, 180, 5)}
              {num('noise_px', 'Noise px', 'Landmark noise in pixels at 1080p', 0, 10, 0.5)}
              {num('missing', 'Missing', 'Fraction of landmarks randomly missing', 0, 0.5, 0.05)}
              {num('follow_delay', 'Follow delay s', 'Follow starts this many seconds after the lead', 0, 0.5, 0.05)}
              {num('height_ratio', 'Height ratio', 'Follow height relative to lead', 0.7, 1.3, 0.05)}
              <label className="tst-ctl" title="Hide the follow for 1 s">
                <input type="checkbox" checked={occlusion} onChange={(e) => setOcclusion(e.target.checked)} />
                Occlusion
              </label>
              <Button variant="primary" size="sm" onClick={() => runDemo()}>
                Generate &amp; analyse
              </Button>
            </div>
          ) : (
            <>
              <div className="tst-controls">
                <label className="tst-ctl" title="Pose JSON exported from Studio (/api/videos/<id>/pose-data)">
                  Pose JSON <input ref={poseFileRef} type="file" accept=".json,application/json" />
                </label>
                <label className="tst-ctl" title="Optional: the matching local video. It is played in your browser only and never uploaded.">
                  Video (optional) <input ref={videoFileRef} type="file" accept="video/*" />
                </label>
                <label className="tst-ctl" title="Width / height; filled in from the video if given">
                  Aspect
                  <input
                    className="input tst-sm tst-num tst-num--wide"
                    type="number"
                    step={0.0001}
                    placeholder="1.7778"
                    value={aspectInput}
                    onChange={(e) => setAspectInput(e.target.value)}
                  />
                </label>
              </div>
              <div className="tst-controls">
                <label className="tst-ctl">
                  <input type="checkbox" checked={authorised} onChange={(e) => setAuthorised(e.target.checked)} />I am authorised to use this
                  footage (no scraped or quarantined content)
                </label>
                <Button variant="primary" size="sm" onClick={() => runImport()}>
                  Analyse
                </Button>
                <span className="tst-label">{impStatus}</span>
              </div>
            </>
          )}

          {banner && <div className="tst-banner">{banner}</div>}

          <Stage
            pose={lab?.pose ?? null}
            analysis={analysis}
            aspect={lab?.aspect ?? 16 / 9}
            synthetic={!!lab?.synthetic}
            time={time}
            overlays={overlays}
            videoUrl={videoUrl}
            videoRef={videoRef}
          />
          <div className="tst-controls">
            <Button size="sm" icon={playing ? <Pause /> : <Play />} onClick={toggle} disabled={!analysis}>
              {playing ? 'Pause' : 'Play'}
            </Button>
            <input
              className="tst-scrub"
              type="range"
              min={0}
              max={1000}
              aria-label="Position"
              value={Math.round((1000 * time) / duration)}
              onChange={(e) => seek((Number(e.target.value) / 1000) * duration)}
            />
            <span className="tst-label tst-mono">
              {fmtTime(time)} / {fmtTime(lab ? duration : 0)}
            </span>
            <select className="input tst-sm" title="Playback speed" aria-label="Playback speed" value={rate} onChange={(e) => setRate(e.target.value)}>
              <option value="0.25">0.25×</option>
              <option value="0.5">0.5×</option>
              <option value="1">1×</option>
            </select>
          </div>
        </div>
      </Card>

      <Card title="Movement">
        <div className="tst-stack">
          <div className="tst-controls">
            <select className="input tst-sm" title="Dancer" aria-label="Dancer" value={dancer} onChange={(e) => setDancerSel(e.target.value)}>
              {dancerOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <select className="input tst-sm" title="Metric" aria-label="Metric" value={metric} onChange={(e) => setMetricSel(e.target.value)}>
              {metricGroups.map(([group, items]) => (
                <optgroup key={group} label={group}>
                  {items.map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <label className="tst-ctl">
              <input type="checkbox" checked={overlays.feet} onChange={(e) => setOverlays((o) => ({ ...o, feet: e.target.checked }))} />
              Feet trail
            </label>
            <label className="tst-ctl">
              <input type="checkbox" checked={overlays.hip} onChange={(e) => setOverlays((o) => ({ ...o, hip: e.target.checked }))} />
              Hip path
            </label>
            <label className="tst-ctl">
              <input type="checkbox" checked={overlays.events} onChange={(e) => setOverlays((o) => ({ ...o, events: e.target.checked }))} />
              Event labels
            </label>
            <label className="tst-ctl" title="Show the ground-truth events (synthetic) or your annotations under the graph">
              <input type="checkbox" checked={showTruth} onChange={(e) => setShowTruth(e.target.checked)} />
              Truth
            </label>
            {analysis && <Readout data={analysis} plots={plots} metric={metric} time={time} />}
            <span className="tst-spacer" />
            <Button size="sm" icon={<Download />} onClick={() => exportAnalysis(false)} disabled={!lab}>
              Export
            </Button>
            <Button size="sm" icon={<Download />} onClick={() => exportAnalysis(true)} disabled={!lab}>
              Export AI
            </Button>
          </div>
          {status && <div className="tst-label">{status}</div>}
          <div ref={graphWrap} className="tst-graph-wrap">
            {analysis && (
              <MovementGraph
                data={analysis}
                plots={plots}
                metric={metric}
                events={events}
                maxTime={duration}
                time={time}
                width={graphWidth}
                onSeek={seek}
              />
            )}
            <TruthStrip data={analysis} truth={truth} show={showTruth} maxTime={duration} width={graphWidth} />
          </div>
          <div className="tst-controls">
            <span className="tst-label">Events</span>
            <select className="input tst-sm" aria-label="Event type" value={eventFilter} onChange={(e) => setEventFilter(e.target.value)}>
              {EVENT_FILTERS.map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <span className="tst-label">click an event to jump to it</span>
          </div>
          {analysis && <EventList data={analysis} events={events} filter={eventFilter} time={time} onSeek={seek} />}
        </div>
      </Card>

      {accuracy && analysis && (
        <Card title={accuracy === 'hint' ? 'Accuracy' : `${accuracy.title} — precision / recall, ±120 ms`}>
          {accuracy === 'hint' ? (
            <div className="tst-label">Add annotations below, then “Score vs annotations” to measure accuracy on this clip.</div>
          ) : (
            <AccuracyGrid analysis={analysis} acc={accuracy.acc} note={accuracy.note} />
          )}
        </Card>
      )}

      {mode === 'import' && canAnnotate && analysis && (
        <Card title="Ground-truth annotation">
          <div className="tst-stack">
            <div className="tst-controls">
              <select className="input tst-sm" title="Dancer" aria-label="Annotated dancer" value={annDancer} onChange={(e) => setAnnDancer(e.target.value)}>
                {analysis.dancers.map((x) => (
                  <option key={x.index} value={x.index}>
                    {x.role || `Dancer ${x.index + 1}`}
                  </option>
                ))}
              </select>
              <Button size="sm" title="Shortcut: S" onClick={() => annotate('steps')}>
                Step (S)
              </Button>
              <Button size="sm" title="Shortcut: T" onClick={() => annotate('taps')}>
                Tap (T)
              </Button>
              <select className="input tst-sm" aria-label="Turn direction" value={turnDir} onChange={(e) => setTurnDir(e.target.value)}>
                <option value="right">turn right</option>
                <option value="left">turn left</option>
              </select>
              <select className="input tst-sm" aria-label="Turn rotation" value={turnRot} onChange={(e) => setTurnRot(e.target.value)}>
                <option value="360">360°</option>
                <option value="720">720°</option>
                <option value="180">180°</option>
              </select>
              <Button size="sm" title="Shortcut: R — press at turn start, again at turn end" onClick={annotateTurn}>
                {turnStart === null ? 'Turn start (R)' : 'Turn end (R)'}
              </Button>
              <Button variant="primary" size="sm" onClick={() => runImport(true)}>
                Score vs annotations
              </Button>
            </div>
            {annRows.length ? (
              <div className="tst-events">
                {annRows.map((r) => {
                  const d = analysis.dancers[r.dancer]
                  return (
                    <div key={r.key} className="tst-event" role="button" tabIndex={0} onClick={() => seek(r.t)} onKeyDown={(e) => e.key === 'Enter' && seek(r.t)}>
                      <span className="tst-label">{r.time}</span>
                      <span style={{ color: d ? cssVar(dancerColorVar(d)) : undefined }}>Dancer {r.dancer + 1}</span>
                      <span className="tst-value">{r.what}</span>
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={<X />}
                        label="Remove annotation"
                        onClick={(e) => {
                          e.stopPropagation()
                          r.remove()
                        }}
                      />
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="tst-events__empty">
                No annotations yet. Pause on each foot landing and press S (step) or T (tap); press R at the start and end of each turn.
              </div>
            )}
            <div className="tst-controls">
              <input
                className="input tst-sm"
                type="text"
                placeholder="clip name e.g. founders_basic_01"
                aria-label="Clip name"
                value={annName}
                onChange={(e) => setAnnName(e.target.value)}
              />
              <input
                className="input tst-sm tst-grow"
                type="text"
                placeholder="description (who, where, what)"
                aria-label="Description"
                value={annDesc}
                onChange={(e) => setAnnDesc(e.target.value)}
              />
              <Button size="sm" icon={<Download />} onClick={() => downloadJson(buildMeta(), `${annName || 'clip'}.meta.json`)}>
                Download meta.json
              </Button>
              <Button size="sm" title="Writes benchmarks/clips/<name>.* (local development only)" onClick={saveClip}>
                Save to local benchmark
              </Button>
              <span className="tst-label">{annStatus}</span>
            </div>
          </div>
        </Card>
      )}

      {analysis && (
        <Card title="Summary">
          <MovementSummary data={analysis} />
        </Card>
      )}
    </div>
  )
}

function AccuracyGrid({ analysis, acc, note }: { analysis: Analysis; acc: Accuracy; note: string }) {
  const pr = (x: StepAcc | undefined) =>
    x && x.n_true !== undefined ? (
      <>
        {x.precision ?? '--'} / {x.recall ?? '--'}{' '}
        <span className="tst-label">
          ({x.n_detected} found, {x.n_true} true)
        </span>
      </>
    ) : (
      '--'
    )
  return (
    <div className="tst-summary">
      <div className="tst-cells">
        {Object.entries(acc || {}).flatMap(([k, a]) => {
          const d = analysis.dancers[Number(k.replace('dancer', ''))]
          const col = d ? cssVar(dancerColorVar(d)) : undefined
          const name = d ? dancerName(d) : k
          const cells: [string, ReactNode][] = [
            ['Steps', pr(a.steps)],
            ['Steps outside turns', pr(a.steps_outside_turns)],
            ['Taps', pr(a.taps)],
            [
              'Turns found',
              a.turns
                ? `${a.turns.matched}/${a.turns.n_true} (direction ok ${a.turns.direction_correct}, rotation ok ${a.turns.rotation_correct})`
                : '--',
            ],
          ]
          if (a.weight_proxy_corr !== undefined) cells.push(['Weight-shift estimate vs truth (r)', a.weight_proxy_corr ?? '--'])
          if (a.elbow_angle_mae_deg !== undefined) cells.push(['Elbow angle error', `${a.elbow_angle_mae_deg ?? '--'}°`])
          return cells.map(([l, v]) => (
            <div key={`${k}-${l}`} className="tst-cell">
              <span className="tst-label" style={{ color: col }}>
                {name} · {l}
              </span>
              <span className="tst-value">{v}</span>
            </div>
          ))
        })}
      </div>
      {note && <div className="tst-note">{note}</div>}
    </div>
  )
}
