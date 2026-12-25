// Video player with the pose skeleton drawn on a canvas over the video, the Studio Pro controls
// (ProPlayer.tsx) and metrics underneath. Analysed videos get a Pose switch, a body-part filter and
// Re-run; others get Analyze. Movement overlays (trails, event labels) are drawn with the skeleton.
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, ScanLine } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, ConfirmDialog, Modal, Switch, toast } from '../../ui'
import { getPoseData, getRoleLabels, type Video } from './api'
import { computeMetrics, type Metrics } from './metrics'
import { MetricsPanel } from './MetricsPanel'
import { drawOverlays } from './movement'
import { useMovement } from './useMovement'
import { cfg, clearCanvas, drawPose, makeProjector, normalizeFrames, personColours, type AppConfig, type BodyFilter, type Frame } from './pose'
import { ProControls, ProStageOverlays } from './ProPlayer'
import { useStudioPro, type ProAction, type ProInitial } from './useStudioPro'

export function VideoPlayer({
  video,
  hasPose,
  config,
  onAnalyze,
  onClose,
  initial,
  proActions,
}: {
  video: Video
  /** Analysis finished for this video (from the list, or a job that just completed). */
  hasPose: boolean
  config: AppConfig | undefined
  /** Start the dancer picker → analysis flow (the page closes the player once it starts). */
  onAnalyze: (video: Video) => void
  onClose: () => void
  /** Deep link: start time and A–B loop (/studio?open=<id>&t=&a=&b=). */
  initial?: ProInitial
  /** Extra buttons for the Pro bar. */
  proActions?: ProAction[]
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [poseOn, setPoseOn] = useState(false)
  const [loading, setLoading] = useState(false)
  const [frames, setFrames] = useState<Frame[] | null>(null)
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [filter, setFilter] = useState<BodyFilter>('')
  const [confirmRerun, setConfirmRerun] = useState(false)

  const roles = useQuery({
    queryKey: ['studio', 'role-labels', video.id],
    queryFn: () => getRoleLabels(video.id),
    enabled: hasPose,
  })
  const roleLabels = roles.data?.labels ?? null
  const colours = useMemo(() => personColours(config), [config])
  const pro = useStudioPro({ video, videoRef, stageRef, initial })
  const movement = useMovement(video.id, videoRef)
  const movementData = movement.data
  const overlays = movement.overlays

  async function togglePose(on: boolean) {
    if (!on) {
      setPoseOn(false)
      clearCanvas(canvasRef.current)
      return
    }
    if (!hasPose) {
      onAnalyze(video)
      return
    }
    if (frames) {
      setPoseOn(true)
      return
    }
    const player = videoRef.current
    player?.pause()
    setLoading(true)
    try {
      const data = await getPoseData(video.id)
      const parsed = normalizeFrames(data.frames ?? [])
      setFrames(parsed)
      setMetrics(computeMetrics(parsed))
      setPoseOn(true)
      player?.play().catch(() => {})
    } catch (err) {
      toast({ tone: 'error', title: 'Could not load pose data', detail: (err as Error).message })
    } finally {
      setLoading(false)
    }
  }

  // Draw loop: every animation frame while playing, once after a seek, a resize or a setting change
  useEffect(() => {
    const player = videoRef.current
    const canvas = canvasRef.current
    if (!poseOn || !frames || !frames.length || !player || !canvas) return
    let raf = 0
    const vis = cfg(config, 'rendering', 'visibility_threshold', 0.5)
    const mc = { lead: colours[0], follow: colours[1], idx: colours }
    const overlay = movementData
      ? (ctx: CanvasRenderingContext2D, rect: Parameters<typeof makeProjector>[1]) =>
          drawOverlays(ctx, movementData, overlays, makeProjector(frames, rect, vis), player.currentTime, mc)
      : undefined
    const draw = () => drawPose({ canvas, video: player, frames, config, roleLabels, filter, overlay })
    const loop = () => {
      draw()
      raf = requestAnimationFrame(loop)
    }
    const start = () => {
      if (!raf) loop()
    }
    const stop = () => {
      cancelAnimationFrame(raf)
      raf = 0
      draw()
    }
    player.addEventListener('play', start)
    player.addEventListener('pause', stop)
    player.addEventListener('seeked', draw)
    player.addEventListener('loadedmetadata', draw)
    const ro = new ResizeObserver(draw)
    if (canvas.parentElement) ro.observe(canvas.parentElement)
    if (player.paused) draw()
    else start()
    return () => {
      cancelAnimationFrame(raf)
      player.removeEventListener('play', start)
      player.removeEventListener('pause', stop)
      player.removeEventListener('seeked', draw)
      player.removeEventListener('loadedmetadata', draw)
      ro.disconnect()
      clearCanvas(canvas)
    }
  }, [poseOn, frames, config, roleLabels, filter, movementData, overlays, colours])

  const actions = hasPose ? (
    <div className="studio-player__controls">
      <label className="studio-player__switch">
        <Switch checked={poseOn} onChange={togglePose} label="Show pose" disabled={loading} />
        <span>Pose</span>
      </label>
      {poseOn && (
        <select
          className="input studio-player__select"
          value={filter}
          onChange={(e) => setFilter(e.target.value as BodyFilter)}
          aria-label="Body part"
        >
          <option value="">Full body</option>
          <option value="upper">Upper body</option>
          <option value="lower">Lower body</option>
        </select>
      )}
      <Button size="sm" variant="ghost" icon={<RefreshCw />} onClick={() => setConfirmRerun(true)}>
        Re-run
      </Button>
    </div>
  ) : (
    <Button size="sm" variant="primary" icon={<ScanLine />} onClick={() => onAnalyze(video)}>
      Analyze
    </Button>
  )

  return (
    <>
      <Modal size="lg" title={<><span className="modal__tag">#{video.id}</span>{video.title}</>} actions={actions} onClose={onClose}>
        <div className="studio-player">
          <div ref={stageRef} className={`studio-player__stage${pro.mirror ? ' is-mirrored' : ''}`}>
            <video ref={videoRef} className="studio-player__video" src={video.gcs_url ?? ''} controls autoPlay playsInline />
            <canvas ref={canvasRef} className="studio-player__canvas" aria-hidden />
            <ProStageOverlays pro={pro} />
            {loading && <div className="studio-player__loading">Loading pose data…</div>}
          </div>
          <ProControls pro={pro} actions={proActions} />
          {poseOn && metrics && (
            <MetricsPanel metrics={metrics} videoRef={videoRef} config={config} colours={colours} movement={movement} />
          )}
        </div>
      </Modal>
      {confirmRerun && (
        <ConfirmDialog
          title="Re-run analysis?"
          message="This deletes the existing pose data and runs a new analysis. Previous results will be replaced."
          confirmLabel="Re-run"
          tone="primary"
          onConfirm={() => onAnalyze(video)}
          onClose={() => setConfirmRerun(false)}
        />
      )}
    </>
  )
}
