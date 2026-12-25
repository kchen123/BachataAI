// Pose skeleton overlay: frame lookup, interpolation between frames, and drawing onto a canvas
// laid over the video. Pure functions; the player owns the canvas and the animation loop.
// Skeleton colours come from the app config (GET /api/app-config), not from the design tokens.

export type Keypoint = { x: number; y: number; visibility: number }
/** COCO-17 keypoints keyed "0".."16" (or an array). */
export type Keypoints = Record<string, Keypoint | undefined>

export type PosePerson = {
  keypoints: Keypoints | string | null
  person_id?: number | string
  track_id?: number | string
  label?: string | null
}

export type PoseFrame = {
  timestamp_sec: number
  persons?: PosePerson[]
  keypoints?: Keypoints | string
  landmarks?: Keypoints | string
}

/** A person whose keypoints are parsed. */
export type Person = Omit<PosePerson, 'keypoints'> & { keypoints: Keypoints | null }
export type Frame = { timestamp_sec: number; persons: Person[] }

export type AppConfig = Record<string, Record<string, unknown> | undefined>

/** A value from the app config, or the fallback when the section or key is missing. */
export function cfg<T>(config: AppConfig | undefined, section: string, key: string, fallback: T): T {
  const s = config?.[section]
  return s && s[key] !== undefined ? (s[key] as T) : fallback
}

export type BodyFilter = '' | 'upper' | 'lower'

export const SKELETON_CONNECTIONS: [number, number][] = [
  [0, 1], [0, 2], [1, 3], [2, 4], // face
  [5, 6], // shoulders
  [5, 7], [7, 9], [6, 8], [8, 10], // arms
  [5, 11], [6, 12], [11, 12], // torso
  [11, 13], [13, 15], [12, 14], [14, 16], // legs
]

const UPPER_KP = new Set([5, 6, 7, 8, 9, 10])
const LOWER_KP = new Set([11, 12, 13, 14, 15, 16])
const ALL_VISIBLE_KP = new Set([5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16])

export function isKpVisible(idx: number, filter: BodyFilter) {
  if (filter === 'upper') return UPPER_KP.has(idx)
  if (filter === 'lower') return LOWER_KP.has(idx)
  return ALL_VISIBLE_KP.has(idx)
}

const parse = (k: Keypoints | string | null | undefined): Keypoints | null => {
  if (!k) return null
  if (typeof k !== 'string') return k
  try {
    return JSON.parse(k) as Keypoints
  } catch {
    return null
  }
}

/** Parse keypoints once and give every frame a persons list (old files have a single person). */
export function normalizeFrames(frames: PoseFrame[]): Frame[] {
  return frames.map((f) => ({
    timestamp_sec: f.timestamp_sec,
    persons: f.persons
      ? f.persons.map((p) => ({ ...p, keypoints: parse(p.keypoints) }))
      : [{ keypoints: parse(f.keypoints ?? f.landmarks) }],
  }))
}

export const kp = (lm: Keypoints, i: number) => lm[String(i)]

/** Keypoints between two persons, `t` of the way from A to B. */
export function lerpPersons(pA: Person | null, pB: Person | null, t: number): Person | null {
  if (!pA && !pB) return null
  if (!pA) return pB
  if (!pB) return pA
  const kpA = pA.keypoints
  const kpB = pB.keypoints
  if (!kpA || !kpB) return pA
  const merged: Keypoints = {}
  for (const k of Object.keys(kpA)) {
    const a = kpA[k]
    const b = kpB[k]
    if (!a || !b) {
      merged[k] = a || b
      continue
    }
    merged[k] = {
      x: a.x + (b.x - a.x) * t,
      y: a.y + (b.y - a.y) * t,
      visibility: a.visibility + (b.visibility - a.visibility) * t,
    }
  }
  return { ...pA, keypoints: merged }
}

/** The persons at `time`, interpolated between the two frames around it. */
export function personsAt(frames: Frame[], time: number): Person[] {
  let before: number | null = null
  let after: number | null = null
  for (let i = 0; i < frames.length; i++) {
    if (frames[i].timestamp_sec <= time) before = i
    else {
      after = i
      break
    }
  }
  if (before === null && after === null) return []
  if (before === null) before = after
  if (after === null || after === before) after = before
  const fA = frames[before!]
  const fB = frames[after!]
  const gap = fB.timestamp_sec - fA.timestamp_sec
  const t = gap > 0.001 ? Math.min(1, Math.max(0, (time - fA.timestamp_sec) / gap)) : 0
  if (!fA.persons.length) return []
  return fA.persons.map((pA, idx) => lerpPersons(pA, fB.persons[idx] ?? null, t)).filter((p): p is Person => !!p)
}

/** Size the canvas to its wrapper (sharp on high-DPI screens); returns the size in CSS pixels. */
export function fitCanvas(canvas: HTMLCanvasElement) {
  const wrapper = canvas.parentElement
  const rect = (wrapper ?? canvas).getBoundingClientRect()
  const dpr = window.devicePixelRatio || 1
  const w = Math.round(rect.width * dpr)
  const h = Math.round(rect.height * dpr)
  if (canvas.width !== w) canvas.width = w
  if (canvas.height !== h) canvas.height = h
  canvas.style.width = `${rect.width}px`
  canvas.style.height = `${rect.height}px`
  const ctx = canvas.getContext('2d')!
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, rect.width, rect.height)
  return { ctx, width: rect.width, height: rect.height }
}

export function clearCanvas(canvas: HTMLCanvasElement | null) {
  if (!canvas) return
  canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height)
}

type Colour = { line: string; dot: string; shadow: string }

/**
 * Draw the skeletons (and the weight arrow) for the video's current time. The canvas covers the
 * whole video box; the picture inside it is letterboxed or pillarboxed, so keypoints are mapped to
 * the picture's area, not the box.
 */
export function drawPose({
  canvas,
  video,
  frames,
  config,
  roleLabels,
  filter,
  overlay,
}: {
  canvas: HTMLCanvasElement
  video: HTMLVideoElement
  frames: Frame[]
  config: AppConfig | undefined
  roleLabels: Record<string, string> | null
  filter: BodyFilter
  /** Drawn after the skeletons (movement trails and event labels), in the same picture area. */
  overlay?: (ctx: CanvasRenderingContext2D, rect: PictureRect) => void
}) {
  const { ctx, width, height } = fitCanvas(canvas)
  if (!width || !height) return
  const rect = pictureRect(video, width, height)
  const persons = personsAt(frames, video.currentTime)
  if (!persons.length) {
    overlay?.(ctx, rect)
    return
  }
  const { w, h, offsetX, offsetY } = rect
  const X = (p: Keypoint) => offsetX + p.x * w
  const Y = (p: Keypoint) => offsetY + p.y * h

  const colours = personColours(config).map((c): Colour => ({ line: c, dot: c, shadow: c }))
  const roleColour: Record<string, Colour> = { lead: colours[0], follow: colours[1] }
  const VIS = cfg(config, 'rendering', 'visibility_threshold', 0.5)
  const lineWidth = cfg(config, 'rendering', 'skeleton_line_width', 2)
  const shadowBlur = cfg(config, 'rendering', 'skeleton_shadow_blur', 4)
  const radius = cfg(config, 'rendering', 'keypoint_dot_radius', 4)

  persons.forEach((person, pIdx) => {
    const lm = person.keypoints
    if (!lm) return
    // Colour by role: the person's own label, then the video's role labels, else by position
    const pid = String(person.person_id ?? person.track_id ?? pIdx)
    const role = person.label || roleLabels?.[pid] || null
    const positional = colours[pIdx] ?? colours[colours.length - 1]
    const colour = role ? (roleColour[role] ?? positional) : positional

    // Bones
    ctx.strokeStyle = colour.line
    ctx.lineWidth = lineWidth
    ctx.shadowColor = colour.shadow
    ctx.shadowBlur = shadowBlur
    for (const [a, b] of SKELETON_CONNECTIONS) {
      if (!isKpVisible(a, filter) || !isKpVisible(b, filter)) continue
      const pa = kp(lm, a)
      const pb = kp(lm, b)
      if (!pa || !pb || pa.visibility < VIS || pb.visibility < VIS) continue
      ctx.globalAlpha = Math.min(pa.visibility, pb.visibility)
      ctx.beginPath()
      ctx.moveTo(X(pa), Y(pa))
      ctx.lineTo(X(pb), Y(pb))
      ctx.stroke()
      ctx.globalAlpha = 1
    }

    // Joints
    ctx.shadowBlur = 0
    ctx.fillStyle = colour.dot
    for (let i = 0; i < 17; i++) {
      if (!isKpVisible(i, filter)) continue
      const p = kp(lm, i)
      if (!p || p.visibility < VIS) continue
      ctx.beginPath()
      ctx.arc(X(p), Y(p), radius, 0, Math.PI * 2)
      ctx.fill()
    }

    drawWeightArrow(ctx, lm, config, w, h, offsetX, offsetY)
  })
  ctx.shadowBlur = 0
  ctx.globalAlpha = 1
  overlay?.(ctx, rect)
}

/** The picture's area inside a video box of width × height (object-fit: contain), in CSS pixels. */
export type PictureRect = { w: number; h: number; offsetX: number; offsetY: number }

export function pictureRect(video: HTMLVideoElement, width: number, height: number): PictureRect {
  const videoAspect = (video.videoWidth || 1) / (video.videoHeight || 1)
  const boxAspect = width / height
  if (videoAspect > boxAspect) {
    const h = width / videoAspect
    return { w: width, h, offsetX: 0, offsetY: (height - h) / 2 }
  }
  const w = height * videoAspect
  return { w, h: height, offsetX: (width - w) / 2, offsetY: 0 }
}

/**
 * (track id, keypoint, time) → canvas position from the pose frames: the frame nearest `t` (within
 * 0.1 s), the person whose person_id / track_id matches, and the keypoint if it is visible enough.
 */
export function makeProjector(frames: Frame[], rect: PictureRect, visibility: number) {
  return (trackId: number | string, k: number, t: number): [number, number] | null => {
    if (!frames.length) return null
    let lo = 0
    let hi = frames.length - 1
    while (lo < hi) {
      const m = (lo + hi) >> 1
      if (frames[m].timestamp_sec < t) lo = m + 1
      else hi = m
    }
    if (lo > 0 && Math.abs(frames[lo - 1].timestamp_sec - t) < Math.abs(frames[lo].timestamp_sec - t)) lo--
    const f = frames[lo]
    if (Math.abs(f.timestamp_sec - t) > 0.1) return null
    const person = f.persons.find((p) => String(p.person_id ?? p.track_id) === String(trackId))
    const a = person?.keypoints ? kp(person.keypoints, k) : undefined
    if (!a || a.visibility < visibility) return null
    return [rect.offsetX + a.x * rect.w, rect.offsetY + a.y * rect.h]
  }
}

/** Lead, follow, person 3, person 4: from the config's rendering.colors. */
export function personColours(config: AppConfig | undefined): string[] {
  const rc = (config?.rendering?.colors ?? {}) as Record<string, string | undefined>
  return [rc.lead || '#00ff88', rc.follow || '#4da6ff', rc.person3 || '#cc66ff', rc.person4 || '#ffcc00']
}

/** One arrow from the torso centre, pointing where the weight is (green balanced → red off-balance). */
function drawWeightArrow(
  ctx: CanvasRenderingContext2D,
  lm: Keypoints,
  config: AppConfig | undefined,
  w: number,
  h: number,
  offsetX: number,
  offsetY: number,
) {
  const ls = kp(lm, 5), rs = kp(lm, 6)
  const lhi = kp(lm, 11), rhi = kp(lm, 12)
  const la = kp(lm, 15), ra = kp(lm, 16)
  const vis = cfg(config, 'weight_arrow', 'visibility_threshold', 0.4)
  if (!ls || !rs || !lhi || !rhi || !la || !ra) return
  if ([ls, rs, lhi, rhi, la, ra].some((p) => !(p.visibility > vis))) return

  const cx = offsetX + ((ls.x + rs.x + lhi.x + rhi.x) / 4) * w
  const cy = offsetY + ((ls.y + rs.y + lhi.y + rhi.y) / 4) * h
  const bodyScale = Math.abs(rs.x - ls.x) * w

  // Left / right
  const hipCx = (lhi.x + rhi.x) / 2
  const dL = Math.abs(hipCx - la.x)
  const dR = Math.abs(hipCx - ra.x)
  const lrT = dL + dR
  const dx = lrT > 0.001 ? (1 - dL / lrT - 0.5) * 2 : 0 // -1 to 1

  // Front / back
  const ankMidX = (la.x + ra.x) / 2
  const ankMidY = (la.y + ra.y) / 2
  const hipCy = (lhi.y + rhi.y) / 2
  const tH = ankMidY - hipCy
  const dy = Math.abs(tH) > 0.01 ? (-(hipCx - ankMidX) / Math.abs(tH)) * 2 : 0

  const mag = Math.sqrt(dx * dx + dy * dy)
  if (mag <= cfg(config, 'weight_arrow', 'min_magnitude', 0.08)) return

  const arrLen = Math.min(mag, 1) * bodyScale * cfg(config, 'weight_arrow', 'length_scale', 0.8)
  const nx = dx / mag
  const ny = dy / mag
  const tipX = cx + nx * arrLen
  const tipY = cy + ny * arrLen
  const headL = cfg(config, 'weight_arrow', 'head_length', 10)

  let colour: string
  if (mag < cfg(config, 'weight_arrow', 'balanced_threshold', 0.3)) colour = cfg(config, 'weight_arrow', 'color_balanced', '#00ff88')
  else if (mag < cfg(config, 'weight_arrow', 'moderate_threshold', 0.6)) colour = cfg(config, 'weight_arrow', 'color_moderate', '#ffaa00')
  else colour = cfg(config, 'weight_arrow', 'color_off_balance', '#ff2222')

  ctx.shadowBlur = cfg(config, 'weight_arrow', 'shadow_blur', 6)
  ctx.shadowColor = colour
  ctx.strokeStyle = colour
  ctx.fillStyle = colour
  ctx.lineWidth = cfg(config, 'weight_arrow', 'line_width', 3)
  ctx.globalAlpha = 0.9

  ctx.beginPath()
  ctx.moveTo(cx, cy)
  ctx.lineTo(tipX, tipY)
  ctx.stroke()

  const angle = Math.atan2(ny, nx)
  ctx.beginPath()
  ctx.moveTo(tipX, tipY)
  ctx.lineTo(tipX - headL * Math.cos(angle - 0.4), tipY - headL * Math.sin(angle - 0.4))
  ctx.lineTo(tipX - headL * Math.cos(angle + 0.4), tipY - headL * Math.sin(angle + 0.4))
  ctx.closePath()
  ctx.fill()

  ctx.shadowBlur = 0
  ctx.globalAlpha = 1
}
