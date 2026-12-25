// Metrics engine: joint angles and movement speed per person over the pose frames. Pure functions.
import type { Frame, Keypoints } from './pose'

export const JOINT_ANGLES = [
  { name: 'L Elbow', a: 5, b: 7, c: 9 },
  { name: 'R Elbow', a: 6, b: 8, c: 10 },
  { name: 'L Knee', a: 11, b: 13, c: 15 },
  { name: 'R Knee', a: 12, b: 14, c: 16 },
  { name: 'L Hip', a: 5, b: 11, c: 13 },
  { name: 'R Hip', a: 6, b: 12, c: 14 },
] as const

/** Shoulders, hips, knees. */
export const SPEED_JOINTS = [5, 6, 11, 12, 13, 14]

export type AngleSample = { t: number; values: Record<string, number | null> }
export type SpeedSample = { t: number; speed: number }
export type PersonMetrics = { speeds: SpeedSample[]; angles: AngleSample[] }
export type Metrics = { persons: PersonMetrics[] }

/** Angle at joint b (degrees, 0..180) between b→a and b→c; null if any point is unsure. */
export function computeJointAngle(kpts: Keypoints, a: number, b: number, c: number): number | null {
  const kA = kpts[String(a)]
  const kB = kpts[String(b)]
  const kC = kpts[String(c)]
  if (!kA || !kB || !kC) return null
  if (kA.visibility < 0.5 || kB.visibility < 0.5 || kC.visibility < 0.5) return null
  let angle = Math.atan2(kC.y - kB.y, kC.x - kB.x) - Math.atan2(kA.y - kB.y, kA.x - kB.x)
  angle = (Math.abs(angle) * 180) / Math.PI
  if (angle > 180) angle = 360 - angle
  return Math.round(angle)
}

/** Angles for every frame and smoothed speeds for up to two persons (by position in the frame). */
export function computeMetrics(frames: Frame[] | null): Metrics | null {
  if (!frames || frames.length < 2) return null
  const maxP = Math.min(2, Math.max(...frames.map((f) => f.persons.length)))
  const persons: PersonMetrics[] = []

  for (let p = 0; p < maxP; p++) {
    const speeds: SpeedSample[] = []
    const angles: AngleSample[] = []

    for (let i = 0; i < frames.length; i++) {
      const f = frames[i]
      const person = f.persons[p]
      if (!person || !person.keypoints) {
        angles.push({ t: f.timestamp_sec, values: {} })
        continue
      }
      const kpts = person.keypoints

      const values: Record<string, number | null> = {}
      for (const j of JOINT_ANGLES) values[j.name] = computeJointAngle(kpts, j.a, j.b, j.c)
      angles.push({ t: f.timestamp_sec, values })

      if (i > 0) {
        const prev = frames[i - 1].persons[p]
        if (prev && prev.keypoints) {
          const dt = f.timestamp_sec - frames[i - 1].timestamp_sec
          if (dt > 0) {
            let total = 0
            let count = 0
            for (const ji of SPEED_JOINTS) {
              const cur = kpts[String(ji)]
              const prv = prev.keypoints[String(ji)]
              if (cur && prv && cur.visibility > 0.5 && prv.visibility > 0.5) {
                const dx = cur.x - prv.x
                const dy = cur.y - prv.y
                total += Math.sqrt(dx * dx + dy * dy) / dt
                count++
              }
            }
            speeds.push({ t: f.timestamp_sec, speed: count > 0 ? total / count : 0 })
          }
        }
      }
    }

    // 5-sample moving average
    const smoothed = speeds.map((s, i) => {
      let sum = 0
      let n = 0
      for (let j = Math.max(0, i - 2); j <= Math.min(speeds.length - 1, i + 2); j++) {
        sum += speeds[j].speed
        n++
      }
      return { t: s.t, speed: sum / n }
    })

    persons.push({ speeds: smoothed, angles })
  }
  return { persons }
}

/** The angle sample closest to `time`. */
export function closestAngles(samples: AngleSample[], time: number): AngleSample | undefined {
  let closest = samples[0]
  let minDiff = Infinity
  for (const a of samples) {
    const diff = Math.abs(a.t - time)
    if (diff < minDiff) {
      minDiff = diff
      closest = a
    }
  }
  return closest
}
