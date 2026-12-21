// Analysis tab: move matching. Pick an analysed video, mark a move on the timeline, find similar
// segments in other videos (DTW over pose features). The footer backfills features for all videos.
import { Play, Search } from 'lucide-react'
import { useEffect, useRef, useState, type MouseEvent, type PointerEvent as ReactPointerEvent } from 'react'
import { Button } from '../../ui'
import { cx } from '../../ui/cx'
import {
  computeAllFeatures,
  computeFeatures,
  errorMessage,
  findSimilar,
  fmtTime,
  useOverview,
  videoName,
  type Match,
} from './api'
import { Step } from './Step'

const MIN_SEL = 0.5

type Status = { tone: 'info' | 'success' | 'error'; text: string } | null

export function AnalysisTab() {
  const overview = useOverview()
  const videos = overview.data?.analyzed_videos ?? []
  const [videoId, setVideoId] = useState('')
  const video = videos.find((v) => String(v.id) === videoId)

  const playerRef = useRef<HTMLVideoElement>(null)
  const timelineRef = useRef<HTMLDivElement>(null)
  const [duration, setDuration] = useState(0)
  const [sel, setSel] = useState({ start: 0, end: 5 })
  const [dragging, setDragging] = useState<'l' | 'r' | null>(null)

  const [searched, setSearched] = useState(false)
  const [searching, setSearching] = useState(false)
  const [status, setStatus] = useState<Status>(null)
  const [results, setResults] = useState<Match[]>([])
  const [openMatch, setOpenMatch] = useState<number | null>(null)

  const [backfilling, setBackfilling] = useState(false)
  const [backfillStatus, setBackfillStatus] = useState<Status>(null)

  function pickVideo(id: string) {
    setVideoId(id)
    setDuration(0)
    setSel({ start: 0, end: 5 })
    setSearched(false)
    setResults([])
    setStatus(null)
    setOpenMatch(null)
  }

  const seek = (t: number) => {
    if (playerRef.current) playerRef.current.currentTime = t
  }

  const timeAt = (clientX: number) => {
    const rect = timelineRef.current!.getBoundingClientRect()
    return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)) * duration
  }

  function startDrag(which: 'l' | 'r', e: ReactPointerEvent<HTMLDivElement>) {
    e.preventDefault()
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    setDragging(which)
  }

  function onDrag(e: ReactPointerEvent<HTMLDivElement>) {
    if (!dragging || duration <= 0) return
    const t = timeAt(e.clientX)
    setSel((s) =>
      dragging === 'l'
        ? { start: Math.max(0, Math.min(t, s.end - MIN_SEL)), end: s.end }
        : { start: s.start, end: Math.min(duration, Math.max(t, s.start + MIN_SEL)) },
    )
  }

  function endDrag() {
    if (!dragging) return
    setDragging(null)
    seek(sel.start) // preview from the start of the selection
  }

  // Click on the track moves the nearest handle there
  function onTrackClick(e: MouseEvent<HTMLDivElement>) {
    if (duration <= 0) return
    const t = timeAt(e.clientX)
    const next =
      Math.abs(t - sel.start) < Math.abs(t - sel.end)
        ? { start: Math.max(0, Math.min(t, sel.end - MIN_SEL)), end: sel.end }
        : { start: sel.start, end: Math.min(duration, Math.max(t, sel.start + MIN_SEL)) }
    setSel(next)
    seek(next.start)
  }

  async function runSearch() {
    if (!video) return
    setSearched(true)
    setSearching(true)
    setResults([])
    setOpenMatch(null)
    setStatus({ tone: 'info', text: 'Computing features…' })
    try {
      try {
        await computeFeatures(video.id)
      } catch {
        /* features may already exist; find-similar reports if they don't */
      }
      setStatus({ tone: 'info', text: 'Searching across videos…' })
      const data = await findSimilar(video.id, { start_sec: sel.start, end_sec: sel.end, person_id: 0, top_k: 5 })
      if (!data.matches?.length) {
        setStatus({ tone: 'info', text: data.message ? `No similar moves found (${data.message}).` : 'No similar moves found.' })
      } else {
        setResults(data.matches)
        setStatus({ tone: 'success', text: `${data.matches.length} match(es) found` })
      }
    } catch (e) {
      setStatus({ tone: 'error', text: errorMessage(e) })
    } finally {
      setSearching(false)
    }
  }

  async function runBackfill() {
    setBackfilling(true)
    setBackfillStatus(null)
    try {
      const data = await computeAllFeatures()
      setBackfillStatus({ tone: 'success', text: `${data.computed} indexed, ${data.errors} errors` })
    } catch (e) {
      setBackfillStatus({ tone: 'error', text: errorMessage(e) })
    } finally {
      setBackfilling(false)
    }
  }

  const pct = (t: number) => (duration > 0 ? (t / duration) * 100 : 0)
  const selLen = sel.end - sel.start

  return (
    <div className="ctl-steps">
      <Step n={1} title="Select a video">
        <select className="input ctl-select" value={videoId} onChange={(e) => pickVideo(e.target.value)} disabled={overview.isPending}>
          <option value="">{overview.isPending ? 'Loading…' : videos.length ? 'Choose…' : 'No analysed videos'}</option>
          {videos.map((v) => (
            <option key={v.id} value={v.id}>
              {videoName(v)}
            </option>
          ))}
        </select>
        {overview.isError && <p className="ctl-status ctl-status--error">{errorMessage(overview.error)}</p>}
        {video && !video.gcs_url && <p className="ctl-status ctl-status--error">This video has no file URL.</p>}
      </Step>

      {video?.gcs_url && (
        <Step n={2} title="Select a move">
          <div className="ctl-player">
            <video
              ref={playerRef}
              key={video.id}
              src={video.gcs_url}
              controls
              onLoadedMetadata={(e) => {
                const d = e.currentTarget.duration
                setDuration(d)
                setSel({ start: 0, end: Math.min(5, d) })
              }}
            />
          </div>
          <div className="ctl-timeline-wrap">
            <span className="ctl-time">{fmtTime(0)}</span>
            <div
              ref={timelineRef}
              className="ctl-timeline"
              onClick={onTrackClick}
              onPointerMove={onDrag}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
            >
              <div className="ctl-timeline__track" />
              <div className="ctl-timeline__sel" style={{ left: `${pct(sel.start)}%`, width: `${pct(sel.end) - pct(sel.start)}%` }} />
              <div
                className={cx('ctl-timeline__handle', dragging === 'l' && 'is-dragging')}
                style={{ left: `${pct(sel.start)}%` }}
                onPointerDown={(e) => startDrag('l', e)}
                onClick={(e) => e.stopPropagation()}
                role="slider"
                aria-label="Selection start"
                aria-valuenow={sel.start}
              />
              <div
                className={cx('ctl-timeline__handle', dragging === 'r' && 'is-dragging')}
                style={{ left: `${pct(sel.end)}%` }}
                onPointerDown={(e) => startDrag('r', e)}
                onClick={(e) => e.stopPropagation()}
                role="slider"
                aria-label="Selection end"
                aria-valuenow={sel.end}
              />
            </div>
            <span className="ctl-time">{fmtTime(duration)}</span>
          </div>
          <div className="ctl-range-info">
            <span>
              {duration > 0 ? `${fmtTime(sel.start)} — ${fmtTime(sel.end)} (${selLen.toFixed(1)}s)` : 'Drag the handles to select a range'}
            </span>
            <Button variant="primary" size="sm" icon={<Search />} onClick={runSearch} disabled={searching || duration <= 0 || selLen < MIN_SEL}>
              {searching ? 'Searching…' : 'Find similar'}
            </Button>
          </div>
        </Step>
      )}

      {video && searched && (
        <Step n={3} title="Matches">
          {status && <p className={cx('ctl-status', `ctl-status--${status.tone}`)}>{status.text}</p>}
          <div className="ctl-matches">
            {results.map((m, i) => (
              <div key={`${m.video_id}-${m.start_sec}-${i}`} className="ctl-match">
                <button type="button" className="ctl-match__head" onClick={() => setOpenMatch(openMatch === i ? null : i)}>
                  {m.thumbnail_url ? <img className="ctl-match__thumb" src={m.thumbnail_url} alt="" /> : <span className="ctl-match__thumb" />}
                  <span className="ctl-match__info">
                    <span className="ctl-match__title">{m.title || `Video #${m.video_id}`}</span>
                    <span className="ctl-match__meta">
                      {fmtTime(m.start_sec)} — {fmtTime(m.end_sec)} · <strong>{m.score}%</strong>
                    </span>
                  </span>
                  <Play className="ctl-match__play" />
                </button>
                {openMatch === i && m.gcs_url && <MatchClip url={m.gcs_url} start={m.start_sec} end={m.end_sec} />}
              </div>
            ))}
          </div>
        </Step>
      )}

      <div className="ctl-footer">
        <Button size="sm" onClick={runBackfill} disabled={backfilling}>
          {backfilling ? 'Indexing…' : 'Reindex all videos'}
        </Button>
        {backfillStatus && <span className={cx('ctl-status', `ctl-status--${backfillStatus.tone}`)}>{backfillStatus.text}</span>}
      </div>
    </div>
  )
}

/** A matched segment, playing in a loop between start and end. */
function MatchClip({ url, start, end }: { url: string; start: number; end: number }) {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    ref.current?.play().catch(() => {})
  }, [])
  return (
    <video
      ref={ref}
      className="ctl-match__video"
      controls
      autoPlay
      src={`${url}#t=${start.toFixed(1)},${end.toFixed(1)}`}
      onLoadedMetadata={(e) => {
        e.currentTarget.currentTime = start
      }}
      onTimeUpdate={(e) => {
        if (e.currentTarget.currentTime >= end) e.currentTarget.currentTime = start
      }}
    />
  )
}
