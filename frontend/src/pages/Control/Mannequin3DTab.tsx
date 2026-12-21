// 3D tab: replay a video's 2D pose data as 3D mannequins (Three.js). Depth is estimated from
// shoulder foreshortening and bone-length constraints; it is a rough lift, not a 3D model.
import { Pause, Play } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { Button } from '../../ui'
import { cx } from '../../ui/cx'
import { errorMessage, fmtTime, getPoseData, useOverview, videoName, type Keypoint, type PoseData, type PoseFrame } from './api'
import { Step } from './Step'

const MAX_PERSONS = 2

// COCO skeleton bones: [from, to]
const SKELETON: [number, number][] = [
  [0, 1], [0, 2], [1, 3], [2, 4], // head
  [5, 6], [5, 7], [7, 9], [6, 8], [8, 10], // arms
  [5, 11], [6, 12], [11, 12], // torso
  [11, 13], [13, 15], [12, 14], [14, 16], // legs
]

// Body proportions for depth estimation, relative to torso height
const EXPECTED_SHOULDER_W = 0.72
const BONE_LENGTHS: Record<string, number> = {
  '5-7': 0.52, '7-9': 0.44, '6-8': 0.52, '8-10': 0.44,
  '11-13': 0.72, '13-15': 0.68, '12-14': 0.72, '14-16': 0.68,
}

// Mannequin colours per person (pose colours, fixed in both themes)
const PERSON_STYLES = [
  { skin: 0xd4a574, shirt: 0x2a4a6b, pants: 0x1a2a3a },
  { skin: 0xe8c4a0, shirt: 0x6b2a4a, pants: 0x3a1a2a },
]

function limbRadius(a: number, b: number) {
  if (a < 5 || b < 5) return 0.008 // head links
  if ((a === 5 && b === 6) || (a === 11 && b === 12)) return 0 // torso box instead
  if ((a === 5 && b === 11) || (a === 6 && b === 12)) return 0
  if ((a === 5 && b === 7) || (a === 6 && b === 8)) return 0.022 // upper arm
  if ((a === 7 && b === 9) || (a === 8 && b === 10)) return 0.016 // forearm
  if ((a === 11 && b === 13) || (a === 12 && b === 14)) return 0.032 // thigh
  if ((a === 13 && b === 15) || (a === 14 && b === 16)) return 0.024 // shin
  return 0.015
}

type Pt = { x: number; y: number; z: number; vis: number }

/** Lift 2D keypoints (normalised 0..1) to rough 3D. */
function liftTo3d(kpts: Record<string, Keypoint>, visThresh = 0.15): Record<number, Pt> {
  const pts: Record<number, Pt> = {}
  for (let i = 0; i < 17; i++) {
    const kp = kpts[String(i)]
    if (kp && ((kp.visibility ?? 0) > visThresh || (kp.x > 0 && kp.y > 0))) {
      pts[i] = { x: kp.x, y: kp.y, vis: kp.visibility || 0, z: 0 }
    }
  }
  // Depth needs the torso; without it, stay flat
  if (!pts[5] || !pts[6] || !pts[11] || !pts[12]) return pts

  const smx = (pts[5].x + pts[6].x) / 2, smy = (pts[5].y + pts[6].y) / 2
  const hmx = (pts[11].x + pts[12].x) / 2, hmy = (pts[11].y + pts[12].y) / 2
  const torsoH = Math.hypot(smx - hmx, smy - hmy)
  if (torsoH < 1e-4) return pts

  // Facing angle from shoulder foreshortening
  const obsW = Math.hypot(pts[5].x - pts[6].x, pts[5].y - pts[6].y)
  const expW = EXPECTED_SHOULDER_W * torsoH
  const facing = obsW < expW ? Math.acos(Math.max(0, Math.min(1, obsW / expW))) : 0
  // Rotation sign: shoulder midpoint shifted from hip midpoint
  const sign = smx - hmx > 0 ? -1 : 1

  const halfSW = expW / 2
  pts[5].z = sign * halfSW * Math.sin(facing)
  pts[6].z = -sign * halfSW * Math.sin(facing)
  const halfHW = (0.5 * torsoH) / 2
  pts[11].z = sign * halfHW * Math.sin(facing)
  pts[12].z = -sign * halfHW * Math.sin(facing)

  // Propagate depth down the limbs with bone-length constraints
  const chains: [number, number][] = [[5, 7], [7, 9], [6, 8], [8, 10], [11, 13], [13, 15], [12, 14], [14, 16]]
  for (const [pi, ci] of chains) {
    if (!pts[pi] || !pts[ci]) continue
    const expLen = (BONE_LENGTHS[`${pi}-${ci}`] || 0.5) * torsoH
    const obsLen = Math.hypot(pts[ci].x - pts[pi].x, pts[ci].y - pts[pi].y)
    const dz = obsLen < expLen ? Math.sqrt(expLen ** 2 - obsLen ** 2) : 0
    const pz = pts[pi].z
    pts[ci].z = Math.abs(pz) > 1e-3 ? pz + Math.sign(pz) * dz * 0.5 : 0
  }
  return pts
}

/** Normalised pose coords to scene coords. */
const toScene = (p: { x: number; y: number; z: number }) => new THREE.Vector3((p.x - 0.5) * 2, -(p.y - 0.5) * 2, p.z * 2)

const Y_UP = new THREE.Vector3(0, 1, 0)

function placeLimb(mesh: THREE.Mesh, a: THREE.Vector3, b: THREE.Vector3) {
  const dir = new THREE.Vector3().subVectors(b, a)
  const len = dir.length()
  if (len < 1e-4) {
    mesh.visible = false
    return
  }
  mesh.position.lerpVectors(a, b, 0.5)
  mesh.scale.y = len
  mesh.quaternion.setFromUnitVectors(Y_UP, dir.normalize())
  mesh.visible = true
}

type Person = {
  joints: THREE.Vector3[]
  head: THREE.Mesh
  torso: THREE.Mesh
  hipBlock: THREE.Mesh
  limbs: (THREE.Mesh | null)[]
  jointSpheres: { idx: number; mesh: THREE.Mesh }[]
  handL: THREE.Mesh
  handR: THREE.Mesh
}

function buildPerson(scene: THREE.Scene, pid: number): Person {
  const st = PERSON_STYLES[pid % PERSON_STYLES.length]
  const skin = new THREE.MeshPhongMaterial({ color: st.skin, shininess: 30 })
  const shirt = new THREE.MeshPhongMaterial({ color: st.shirt, shininess: 15 })
  const pants = new THREE.MeshPhongMaterial({ color: st.pants, shininess: 10 })
  const add = (geo: THREE.BufferGeometry, mat: THREE.Material) => {
    const m = new THREE.Mesh(geo, mat)
    m.visible = false
    scene.add(m)
    return m
  }
  const limbs = SKELETON.map(([a, b]) => {
    const r = limbRadius(a, b)
    if (r <= 0) return null
    return add(new THREE.CylinderGeometry(r, r * 0.85, 1, 8, 1), a >= 11 && b >= 11 ? pants : skin)
  })
  const jsGeo = new THREE.SphereGeometry(0.018, 8, 6)
  const jointSpheres = []
  for (let i = 7; i <= 16; i++) jointSpheres.push({ idx: i, mesh: add(jsGeo, i >= 13 ? pants : skin) }) // elbows..ankles
  const handGeo = new THREE.SphereGeometry(0.02, 8, 6)
  return {
    joints: Array.from({ length: 17 }, () => new THREE.Vector3()),
    head: add(new THREE.SphereGeometry(0.055, 12, 10), skin),
    torso: add(new THREE.BoxGeometry(1, 1, 0.5), shirt),
    hipBlock: add(new THREE.BoxGeometry(1, 0.3, 0.5), pants),
    limbs,
    jointSpheres,
    handL: add(handGeo, skin),
    handR: add(handGeo, skin),
  }
}

function hidePerson(g: Person) {
  g.head.visible = g.torso.visible = g.hipBlock.visible = g.handL.visible = g.handR.visible = false
  g.limbs.forEach((l) => l && (l.visible = false))
  g.jointSpheres.forEach((js) => (js.mesh.visible = false))
}

function poseFrame(groups: Person[], frame: PoseFrame | undefined) {
  groups.forEach(hidePerson)
  ;(frame?.persons ?? []).forEach((p, pIdx) => {
    if (pIdx >= MAX_PERSONS || !p.keypoints) return
    const g = groups[pIdx]
    const pts = liftTo3d(p.keypoints)
    for (let i = 0; i < 17; i++) if (pts[i]) g.joints[i].copy(toScene(pts[i]))

    // Head at the nose, else above the shoulder midpoint
    if (pts[0]) {
      g.head.position.copy(toScene(pts[0]))
      g.head.position.y += 0.04
      g.head.visible = true
    } else if (pts[5] && pts[6]) {
      g.head.position.copy(toScene({ x: (pts[5].x + pts[6].x) / 2, y: (pts[5].y + pts[6].y) / 2 - 0.06, z: (pts[5].z + pts[6].z) / 2 }))
      g.head.visible = true
    }

    // Torso box between shoulders and hips, plus a hip block
    if (pts[5] && pts[6] && pts[11] && pts[12]) {
      const ls = toScene(pts[5]), rs = toScene(pts[6]), lh = toScene(pts[11]), rh = toScene(pts[12])
      const mid = new THREE.Vector3().addVectors(ls, rs).add(lh).add(rh).multiplyScalar(0.25)
      const sw = ls.distanceTo(rs)
      const shoulderMid = new THREE.Vector3().lerpVectors(ls, rs, 0.5)
      const hipMid = new THREE.Vector3().lerpVectors(lh, rh, 0.5)
      const torsoH = shoulderMid.distanceTo(hipMid)
      const hw = lh.distanceTo(rh)

      g.torso.position.copy(mid)
      g.torso.position.y += torsoH * 0.1 // chest sits a little high
      g.torso.scale.set(sw, torsoH * 0.75, Math.max(sw * 0.4, 0.04))
      const shoulderDir = new THREE.Vector3().subVectors(rs, ls).normalize()
      const spineDir = new THREE.Vector3().subVectors(shoulderMid, hipMid).normalize()
      const fwd = new THREE.Vector3().crossVectors(shoulderDir, spineDir).normalize()
      g.torso.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(shoulderDir, spineDir, fwd))
      g.torso.visible = true

      g.hipBlock.position.copy(hipMid)
      g.hipBlock.scale.set(hw * 1.1, torsoH * 0.2, Math.max(hw * 0.5, 0.04))
      g.hipBlock.quaternion.copy(g.torso.quaternion)
      g.hipBlock.visible = true
    }

    SKELETON.forEach(([a, b], i) => {
      const limb = g.limbs[i]
      if (limb && pts[a] && pts[b]) placeLimb(limb, g.joints[a], g.joints[b])
    })
    g.jointSpheres.forEach((js) => {
      if (pts[js.idx]) {
        js.mesh.position.copy(g.joints[js.idx])
        js.mesh.visible = true
      }
    })
    if (pts[9]) {
      g.handL.position.copy(g.joints[9])
      g.handL.visible = true
    }
    if (pts[10]) {
      g.handR.position.copy(g.joints[10])
      g.handR.visible = true
    }
  })
}

/** The Three.js view. Built once on mount, torn down (and GPU memory freed) on unmount. */
function MannequinViewer({ frame, active }: { frame: PoseFrame | undefined; active: boolean }) {
  const hostRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<{ groups: Person[]; renderer: THREE.WebGLRenderer; tick: () => void } | null>(null)

  useEffect(() => {
    const host = hostRef.current!
    const w = host.clientWidth || 1, h = host.clientHeight || 1

    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(50, w / h, 0.01, 10)
    camera.position.set(0, 0, 2.5)
    // Transparent canvas: the host's background shows through
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(window.devicePixelRatio)
    renderer.setSize(w, h)
    host.appendChild(renderer.domElement)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.target.set(0, -0.3, 0)

    const grid = new THREE.GridHelper(2, 10, 0x333333, 0x222222)
    grid.position.y = -1
    scene.add(grid)
    scene.add(new THREE.AmbientLight(0xffffff, 0.6))
    const dir = new THREE.DirectionalLight(0xffffff, 0.8)
    dir.position.set(1, 2, 2)
    scene.add(dir)

    const groups = Array.from({ length: MAX_PERSONS }, (_, pid) => buildPerson(scene, pid))
    const tick = () => {
      controls.update()
      renderer.render(scene, camera)
    }
    sceneRef.current = { groups, renderer, tick }

    const ro = new ResizeObserver(() => {
      const w2 = host.clientWidth, h2 = host.clientHeight
      if (!w2 || !h2) return // hidden tab
      camera.aspect = w2 / h2
      camera.updateProjectionMatrix()
      renderer.setSize(w2, h2)
    })
    ro.observe(host)

    return () => {
      sceneRef.current = null
      ro.disconnect()
      renderer.setAnimationLoop(null)
      controls.dispose()
      const geos = new Set<THREE.BufferGeometry>()
      const mats = new Set<THREE.Material>()
      scene.traverse((o) => {
        const m = o as THREE.Mesh | THREE.LineSegments
        if (m.geometry) geos.add(m.geometry)
        if (m.material) (Array.isArray(m.material) ? m.material : [m.material]).forEach((x) => mats.add(x))
      })
      geos.forEach((g) => g.dispose())
      mats.forEach((m) => m.dispose())
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [])

  // Render loop only while the tab is visible
  useEffect(() => {
    const s = sceneRef.current
    if (!s) return
    s.renderer.setAnimationLoop(active ? s.tick : null)
    return () => s.renderer.setAnimationLoop(null)
  }, [active])

  useEffect(() => {
    if (sceneRef.current) poseFrame(sceneRef.current.groups, frame)
  }, [frame])

  return <div ref={hostRef} className="ctl-3d__canvas" />
}

export function Mannequin3DTab({ active }: { active: boolean }) {
  const overview = useOverview()
  const videos = overview.data?.analyzed_videos ?? []
  const [videoId, setVideoId] = useState('')
  const [pose, setPose] = useState<PoseData | null>(null)
  const [status, setStatus] = useState<{ text: string; tone: 'info' | 'success' | 'error' } | null>(null)
  const [frameIdx, setFrameIdx] = useState(0)
  const [playing, setPlaying] = useState(false)
  const loadId = useRef(0)

  async function pickVideo(id: string) {
    const run = ++loadId.current
    setVideoId(id)
    setPose(null)
    setFrameIdx(0)
    setPlaying(false)
    setStatus(null)
    if (!id) return
    setStatus({ text: 'Loading pose data…', tone: 'info' })
    try {
      const data = await getPoseData(Number(id))
      if (run !== loadId.current) return
      setPose({ ...data, frames: data.frames ?? [] })
      setStatus({ text: `${(data.frames ?? []).length} frames loaded`, tone: 'success' })
      window.setTimeout(() => run === loadId.current && setStatus(null), 2000)
    } catch (e) {
      if (run === loadId.current) setStatus({ text: `Error: ${errorMessage(e)}`, tone: 'error' })
    }
  }

  // Playback at roughly the pose data's fps; stops when the tab is hidden
  const isPlaying = playing && active && !!pose
  useEffect(() => {
    if (!isPlaying || !pose) return
    const fps = pose.fps || 15
    const n = pose.frames.length
    let last = 0
    let raf = 0
    const loop = (now: number) => {
      if (now - last > 1000 / fps) {
        setFrameIdx((i) => (i + 1 >= n ? 0 : i + 1))
        last = now
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [isPlaying, pose])

  const frames = pose?.frames ?? []
  const frame = frames[frameIdx]
  const persons = frame?.persons ?? []
  const labels = persons.flatMap((p, i) => (i < MAX_PERSONS && p.keypoints ? [p.label || `Person ${i}`] : []))
  const lastTs = frames.length ? frames[frames.length - 1].timestamp_sec || 0 : 0

  return (
    <div className="ctl-steps">
      <Step n={1} title="Select a video">
        <div className="ctl-inline">
          <select className="input ctl-select" value={videoId} onChange={(e) => pickVideo(e.target.value)} disabled={overview.isPending}>
            <option value="">{overview.isPending ? 'Loading…' : videos.length ? 'Choose…' : 'No analysed videos'}</option>
            {videos.map((v) => (
              <option key={v.id} value={v.id}>
                {videoName(v)}
              </option>
            ))}
          </select>
          {status && <span className={cx('ctl-status', `ctl-status--${status.tone}`)}>{status.text}</span>}
        </div>
      </Step>

      {pose && (
        <Step n={2} title="3D skeleton">
          <div className="ctl-3d">
            <MannequinViewer frame={frame} active={active} />
            <div className="ctl-3d__info">
              Frame {frameIdx}/{frames.length} | {fmtTime(frame?.timestamp_sec || 0)} | {labels.join(' + ')}
            </div>
          </div>
          <div className="ctl-scrub">
            <span className="ctl-time">{fmtTime(frame?.timestamp_sec || 0)}</span>
            <input
              type="range"
              min={0}
              max={Math.max(0, frames.length - 1)}
              value={frameIdx}
              onChange={(e) => setFrameIdx(Number(e.target.value))}
              aria-label="Frame"
            />
            <span className="ctl-time">{fmtTime(lastTs)}</span>
          </div>
          <div className="ctl-inline">
            <Button size="sm" icon={playing ? <Pause /> : <Play />} onClick={() => setPlaying(!playing)} disabled={!frames.length}>
              {playing ? 'Pause' : 'Play'}
            </Button>
            <span className="ctl-muted ctl-push">{persons.length} dancers</span>
          </div>
        </Step>
      )}
    </div>
  )
}
