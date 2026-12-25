// Report: a grounded coach report for one video (strengths, top corrections with evidence and drills,
// a one-week plan), plus an optional AI narrative when an LLM provider is configured.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card } from '../../ui'
import { buildReport, errorMessage, studioUrl, usd, useLibrary, useStatus, useUsage, type CoachReport, type DancerReport } from './api'

export function ReportTab({
  presetVideo,
  autoRun,
  onKb,
  onAsk,
}: {
  presetVideo: string
  /** Build the report for the preset video on first render (?video= without ?t=). */
  autoRun: boolean
  onKb: (key: string) => void
  onAsk: (videoId: number, question: string) => void
}) {
  const status = useStatus()
  const usage = useUsage()
  const library = useLibrary()
  const [video, setVideo] = useState(presetVideo)
  const [msg, setMsg] = useState('')
  const [report, setReport] = useState<{ data: CoachReport; vid: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function generate(refresh?: boolean, vid = video) {
    if (!vid) return setMsg('Choose a video.')
    setMsg('Working…')
    setReport(null)
    setBusy(true)
    try {
      const d = await buildReport(vid, refresh)
      setMsg(d.served_from_cache ? 'Saved report (unchanged analysis)' : 'New report')
      setReport({ data: d, vid })
      void usage.refetch()
    } catch (e) {
      setMsg(errorMessage(e) || 'Could not build the report.')
    } finally {
      setBusy(false)
    }
  }

  const ran = useRef(false)
  useEffect(() => {
    if (ran.current || !autoRun || !presetVideo) return
    ran.current = true
    void generate(false, presetVideo)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once for the ?video= preset
  }, [autoRun, presetVideo])

  const st = status.data
  const u = usage.data

  return (
    <div className="coach-stack">
      <p className="coach-intro">
        PASO Coach turns a video's movement analysis (and its song's beat grid, if you've analysed it in Musicality) into a short
        report: what's working, the top corrections with the measured evidence, a drill for each, and a one-week plan. Every number
        comes from the analysis; all values are estimates from 2D video.
      </p>
      <div className="coach-row">
        {!st ? (
          <Badge>…</Badge>
        ) : st.available ? (
          <Badge tone="accent">AI coach: {st.models?.standard} (paid, cost shown per answer)</Badge>
        ) : (
          <Badge>Offline coach: grounded rules, no AI model</Badge>
        )}
        {u && u.calls > 0 && (
          <span className="coach-muted">
            Your AI usage: {u.calls} calls · {u.tokens_in}+{u.tokens_out} tokens · {usd(u.cost_usd)}
          </span>
        )}
      </div>

      <Card title="Coach report" actions={<span className="coach-muted">{msg}</span>}>
        <div className="coach-row">
          <select className="input coach-select" value={video} onChange={(e) => setVideo(e.target.value)} aria-label="Video">
            <option value="">Choose one of your videos…</option>
            {(library.data ?? []).map((v) => (
              <option key={v.id} value={v.id}>
                #{v.id} {v.title}
                {v.has_pose ? '' : ' (no pose yet)'}
              </option>
            ))}
          </select>
          <Button variant="primary" size="sm" disabled={busy} onClick={() => generate()}>
            Generate report
          </Button>
          <Button size="sm" disabled={busy} onClick={() => generate(true)}>
            Regenerate
          </Button>
          <span className="coach-spacer" />
          {report && (
            <Link className="btn btn--secondary btn--sm" to={studioUrl(report.vid)}>
              Open in Studio
            </Link>
          )}
        </div>
      </Card>

      {report && <Report d={report.data} vid={report.vid} onKb={onKb} onAsk={onAsk} />}
    </div>
  )
}

function Report({
  d,
  vid,
  onKb,
  onAsk,
}: {
  d: CoachReport
  vid: string
  onKb: (key: string) => void
  onAsk: (videoId: number, question: string) => void
}) {
  if (!d.available)
    return (
      <div className="coach-card">
        <p className="coach-p">{d.message}</p>
        <div>
          <Link className="btn btn--secondary btn--sm" to={studioUrl(vid)}>
            Open in Studio
          </Link>
        </div>
      </div>
    )
  return (
    <>
      {d.narrative && (
        <div className="coach-card">
          <p className="coach-p">{d.narrative.text}</p>
          <span className="coach-muted">
            {d.narrative.model} · {usd(d.narrative.cost_usd)}
          </span>
        </div>
      )}
      {!d.music && (
        <div className="coach-card coach-card--row">
          <Badge tone="warning">No song analysis</Badge>
          <span>
            Timing and musicality need the song's beat grid. <Link to={`/learn/musicality?video=${vid}`}>Analyse it in Musicality</Link>,
            then regenerate.
          </span>
        </div>
      )}
      {d.dancers.map((dn) => (
        <Dancer key={dn.dancer} dn={dn} vid={vid} onKb={onKb} onAsk={onAsk} />
      ))}
      <section>
        <h3 className="coach-section-title">This week's plan</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th className="num">Day</th>
                <th>Focus</th>
                <th>What to do</th>
              </tr>
            </thead>
            <tbody>
              {d.plan.map((p, i) => (
                <tr key={i}>
                  <td className="num coach-mono">{p.day}</td>
                  <td>{p.focus}</td>
                  <td>
                    {p.items.map((it, k) => (
                      <div key={k}>{it}</div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <p className="coach-muted">{d.caveats.join(' ')}</p>
    </>
  )
}

function Dancer({
  dn,
  vid,
  onKb,
  onAsk,
}: {
  dn: DancerReport
  vid: string
  onKb: (key: string) => void
  onAsk: (videoId: number, question: string) => void
}) {
  return (
    <Card
      title={`Dancer ${dn.dancer + 1}${dn.role ? ` · ${dn.role}` : ''}`}
      actions={
        dn.overall != null && (
          <span className="coach-row">
            <Badge tone="accent">{dn.overall.toFixed(0)}/100</Badge>
            <Badge tone="warning">estimate</Badge>
          </span>
        )
      }
    >
      <p className="coach-p">{dn.summary}</p>
      {dn.strengths.length > 0 && (
        <>
          <h4 className="coach-h4">What's working</h4>
          <div className="coach-chips">
            {dn.strengths.map((s, i) => (
              <span key={i} className="coach-chip coach-chip--static" title={s.evidence}>
                {s.label} {s.score.toFixed(0)}
              </span>
            ))}
          </div>
        </>
      )}
      <h4 className="coach-h4">Top corrections</h4>
      {!dn.corrections.length && <p className="coach-muted">No clear weak spot was measured in this clip.</p>}
      <div className="coach-cards">
        {dn.corrections.map((c, i) => (
          <div key={i} className="coach-card">
            <div className="coach-row">
              <strong>
                {i + 1}. {c.title}
              </strong>
              <span className="coach-spacer" />
              <Badge>{c.skill_label}</Badge>
              {c.reliability !== 'ok' && <Badge tone="warning">{c.reliability}</Badge>}
            </div>
            <dl className="coach-kv">
              <dt>Evidence</dt>
              <dd>{c.evidence}</dd>
              <dt>Why it matters</dt>
              <dd>{c.why}</dd>
              {c.advice && (
                <>
                  <dt>Try</dt>
                  <dd>{c.advice}</dd>
                </>
              )}
              {c.drill && (
                <>
                  <dt>Drill</dt>
                  <dd>
                    <button type="button" className="coach-link" onClick={() => onKb(c.drill!.key)}>
                      <strong>{c.drill.title}</strong>
                    </button>
                    {c.drill.duration_min ? ` (${c.drill.duration_min} min)` : ''}: {c.drill.summary}
                  </dd>
                </>
              )}
              <dt>Re-measure</dt>
              <dd>{c.remeasure}</dd>
            </dl>
            <div className="coach-row">
              <Link className="btn btn--secondary btn--sm" to={studioUrl(vid)}>
                Open in Studio
              </Link>
              <Button size="sm" onClick={() => onAsk(Number(vid), `How do I improve my ${c.skill_label.toLowerCase()}?`)}>
                Ask the coach
              </Button>
            </div>
          </div>
        ))}
      </div>
      {dn.caveats.length > 0 && <p className="coach-muted">{dn.caveats.join(' ')}</p>}
    </Card>
  )
}
