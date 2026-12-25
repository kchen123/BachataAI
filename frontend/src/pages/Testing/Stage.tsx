// Testing lab stage: the (optional, local-only) video with the pose skeletons and the movement
// overlays (feet trail, hip path, event labels) drawn on a canvas over it.
import { useEffect, useRef, type RefObject } from 'react'
import type { Pose, PoseFrame, PoseKeypoint, PosePerson } from './api'
import { resolveVar, useThemeTick, useWidth } from './canvas'
import { COLORS, dancerColorVar, describeEvent, type Analysis } from './movement'

const SKELETON: [number, number][] = [
  [0, 1], [0, 2], [1, 3], [2, 4], [5, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
]
const VIS = 0.3

export type Overlays = { feet: boolean; hip: boolean; events: boolean }

function frameAt(frames: PoseFrame[], t: number): PoseFrame | null {
  if (!frames.length) return null
  let lo = 0
  let hi = frames.length - 1
  while (lo < hi) {
    const m = (lo + hi) >> 1
    if (frames[m].timestamp_sec < t) lo = m + 1
    else hi = m
  }
  if (lo > 0 && Math.abs(frames[lo - 1].timestamp_sec - t) < Math.abs(frames[lo].timestamp_sec - t)) lo--
  return Math.abs(frames[lo].timestamp_sec - t) <= 0.1 ? frames[lo] : null
}

function kpOf(person: PosePerson): Record<string, PoseKeypoint> {
  if (typeof person.keypoints === 'string') {
    try {
      return JSON.parse(person.keypoints)
    } catch {
      return {}
    }
  }
  return person.keypoints || {}
}

export function Stage({
  pose,
  analysis,
  aspect,
  synthetic,
  time,
  overlays,
  videoUrl,
  videoRef,
}: {
  pose: Pose | null
  analysis: Analysis | null
  aspect: number
  synthetic: boolean
  time: number
  overlays: Overlays
  videoUrl: string | null
  videoRef: RefObject<HTMLVideoElement | null>
}) {
  const stageRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const W = useWidth(stageRef)
  const H = Math.round(W / (aspect || 16 / 9))
  const theme = useThemeTick()

  useEffect(() => {
    const c = canvasRef.current
    if (!c || W <= 0) return
    const dpr = window.devicePixelRatio || 1
    c.width = Math.round(W * dpr)
    c.height = Math.round(H * dpr)
    const ctx = c.getContext('2d')!
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, W, H)
    const color = (name: string) => resolveVar(c, name, '#fff')
    if (!videoUrl) {
      ctx.fillStyle = '#1b1b26'
      ctx.fillRect(0, 0, W, H)
      if (synthetic) {
        ctx.fillStyle = '#26303d'
        ctx.fillRect(0, H * 0.93, W, H * 0.07)
      }
    }
    const frames = pose?.frames ?? []
    const personColor = (p: PosePerson, idx: number) => {
      if (p.label === 'lead') return color(COLORS.lead)
      if (p.label === 'follow') return color(COLORS.follow)
      const d = analysis?.dancers.find((x) => String(x.track_id) === String(p.person_id))
      return d ? color(dancerColorVar(d)) : COLORS.idx[idx] ? color(COLORS.idx[idx]) : '#fff'
    }
    const f = frameAt(frames, time)
    if (f) {
      ;(f.persons || []).forEach((p, idx) => {
        const kp = kpOf(p)
        const col = personColor(p, idx)
        ctx.strokeStyle = col
        ctx.fillStyle = col
        ctx.lineWidth = 2.5
        SKELETON.forEach(([a, b]) => {
          const A = kp[String(a)]
          const B = kp[String(b)]
          if (!A || !B || A.visibility < VIS || B.visibility < VIS) return
          ctx.globalAlpha = Math.min(A.visibility, B.visibility)
          ctx.beginPath()
          ctx.moveTo(A.x * W, A.y * H)
          ctx.lineTo(B.x * W, B.y * H)
          ctx.stroke()
        })
        ctx.globalAlpha = 1
        for (let i = 0; i < 17; i++) {
          const P = kp[String(i)]
          if (!P || P.visibility < VIS) continue
          ctx.beginPath()
          ctx.arc(P.x * W, P.y * H, 3, 0, Math.PI * 2)
          ctx.fill()
        }
      })
    }

    // Movement overlays. project(trackId, kp, t) → canvas point or null.
    if (analysis) {
      const project = (trackId: number | string, k: number, tt: number): [number, number] | null => {
        const fr = frameAt(frames, tt)
        if (!fr) return null
        const p = (fr.persons || []).find((x) => String(x.person_id) === String(trackId))
        if (!p) return null
        const P = kpOf(p)[String(k)]
        return P && P.visibility >= VIS ? [P.x * W, P.y * H] : null
      }
      const trail = (trackId: number | string, kps: number[], col: string, width: number) => {
        const pts: ([number, number, number] | null)[] = []
        for (let k = 0; k <= 45; k++) {
          const t = time - k / 30
          if (t < 0) break
          const ps = kps.map((i) => project(trackId, i, t)).filter((x): x is [number, number] => !!x)
          if (ps.length === kps.length)
            pts.push([ps.reduce((a, q) => a + q[0], 0) / ps.length, ps.reduce((a, q) => a + q[1], 0) / ps.length, k / 45])
          else pts.push(null)
        }
        ctx.strokeStyle = col
        ctx.lineWidth = width
        for (let i = 1; i < pts.length; i++) {
          const a = pts[i - 1]
          const b = pts[i]
          if (!a || !b) continue
          ctx.globalAlpha = Math.max(0.05, 1 - b[2]) * 0.85
          ctx.beginPath()
          ctx.moveTo(a[0], a[1])
          ctx.lineTo(b[0], b[1])
          ctx.stroke()
        }
        ctx.globalAlpha = 1
      }
      analysis.dancers.forEach((d) => {
        const col = color(dancerColorVar(d))
        if (overlays.feet) {
          trail(d.track_id, [15], col, 2.5)
          trail(d.track_id, [16], col, 2.5)
        }
        if (overlays.hip) trail(d.track_id, [11, 12], '#ffffff', 2)
      })
      if (overlays.events) {
        analysis.events.forEach((e) => {
          if (!['step', 'tap', 'pivot', 'turn', 'pause'].includes(e.type)) return
          const end = e.t_end !== undefined ? e.t_end : e.t
          const age = time < e.t ? e.t - time : time > end ? time - end : 0
          if (age > 0.35) return
          const d = analysis.dancers[e.dancer]
          if (!d) return
          const kp = e.data?.foot ? (e.data.foot === 'left' ? 15 : 16) : 0
          const p = project(d.track_id, kp, Math.min(Math.max(time, e.t), end))
          if (!p) return
          const label = describeEvent(e) + (e.reliable === false ? ' ?' : '')
          ctx.globalAlpha = (1 - age / 0.35) * (e.reliable === false ? 0.5 : 1)
          ctx.font = 'bold 12px sans-serif'
          ctx.textAlign = 'center'
          const y = kp === 0 ? p[1] - 22 : p[1] + 22
          const tw = ctx.measureText(label).width + 10
          ctx.fillStyle = 'rgba(0,0,0,0.6)'
          ctx.fillRect(p[0] - tw / 2, y - 12, tw, 17)
          ctx.fillStyle = color(dancerColorVar(d))
          ctx.fillText(label, p[0], y)
          ctx.globalAlpha = 1
        })
      }
    }

    if (synthetic) {
      ctx.font = 'bold 13px sans-serif'
      ctx.textAlign = 'left'
      ctx.fillStyle = 'rgba(255,200,0,0.9)'
      ctx.fillText('SYNTHETIC DEMO DATA', 10, 20)
    }
  }, [pose, analysis, synthetic, time, overlays, videoUrl, W, H, theme])

  return (
    <div ref={stageRef} className="tst-stage" style={{ height: H || undefined }}>
      {videoUrl && <video ref={videoRef} src={videoUrl} playsInline muted />}
      <canvas ref={canvasRef} />
    </div>
  )
}
