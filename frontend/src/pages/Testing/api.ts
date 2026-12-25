// Data access for the Testing lab (admin only). Routes: core/api/testing_lab.py (Flask) /
// backend/routers/testing_lab.py. Nothing here touches production storage or the database;
// imported pose files are analysed in memory.
import { api } from '../../api/client'
import type { Analysis, Annotations, TruthEvent } from './movement'

export type PoseKeypoint = { x: number; y: number; visibility: number }
export type PosePerson = {
  person_id?: number | string
  label?: string
  keypoints?: Record<string, PoseKeypoint> | string
}
export type PoseFrame = { timestamp_sec: number; persons?: PosePerson[] }
export type Pose = { frames: PoseFrame[]; [k: string]: unknown }

export type Scenario = { id: string; name: string }

export type DemoParams = {
  bpm: number
  noise_px: number
  missing: number
  follow_delay: number
  height_ratio: number
  occlusion: boolean
}

export type StepAcc = { precision: number | null; recall: number | null; n_detected: number; n_true: number }
export type DancerAccuracy = {
  steps?: StepAcc
  steps_outside_turns?: StepAcc
  taps?: StepAcc
  turns?: { matched: number; n_true: number; direction_correct: number; rotation_correct: number }
  weight_proxy_corr?: number | null
  elbow_angle_mae_deg?: number | null
}
export type Accuracy = Record<string, DancerAccuracy>

export type DemoResult = {
  synthetic: true
  label: string
  scenario: string
  scenario_name: string
  params: DemoParams
  aspect: number
  pose: Pose
  analysis: Analysis
  llm: unknown
  ground_truth: { events: TruthEvent[]; accuracy: Accuracy; note: string }
}

export type ImportResult = {
  synthetic: false
  analysis: Analysis
  llm: unknown
  accuracy_vs_annotations?: Accuracy
  accuracy_note?: string
}

export type ClipMeta = {
  authorised: boolean
  aspect: number | null
  description: string
  source: string
  annotations?: Annotations
}

export const getScenarios = () => api<{ scenarios: Scenario[] }>('/api/testing/movement/scenarios')

export const runDemo = (scenario: string, params: DemoParams) =>
  api<DemoResult>('/api/testing/movement/demo', { method: 'POST', json: { scenario, params } })

export const analyseImport = (body: { pose: Pose; aspect: number | null; annotations: Annotations | null }) =>
  api<ImportResult>('/api/testing/movement/analyse', { method: 'POST', json: body })

export const saveBenchmarkClip = (body: { name: string; pose: Pose | null; meta: ClipMeta }) =>
  api<{ saved: string[] }>('/api/testing/movement/benchmark-clip', { method: 'POST', json: body })

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Save JSON as a download (exports and meta.json). */
export function downloadJson(data: unknown, filename: string) {
  const blob = new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
