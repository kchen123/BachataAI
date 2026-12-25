// Data access for PASO Academy. Routes: core/api/academy.py (Flask) / backend/routers/academy.py,
// plus /api/knowledge/entry/<key> and /api/studio/library for the drill video picker.
import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from '../../api/client'

export type CourseSummary = {
  key: string
  title: string
  level: string | null
  summary: string
  modules: number
  lessons: number
  drills: number
  enrolled: boolean
  percent: number
  completed_lessons: number
  complete: boolean
}

export type LessonOutline = {
  key: string
  index: number
  title: string
  drills: { key: string; title: string; status: string }[]
  unlocked: boolean
  completed: boolean
  started: boolean
}

export type CourseState = {
  course: { key: string; title: string; summary: string }
  enrolled: boolean
  percent: number
  completed_lessons: number
  total_lessons: number
  complete: boolean
  modules: { key: string; title: string; completed: number; total: number; lessons: LessonOutline[] }[]
}

export type Criterion = {
  label: string
  source?: string
  op?: string
  target?: number | [number, number]
  unit?: string | null
  value?: number | string | null
  estimate?: boolean
  status?: string
}

export type DrillResult = {
  status: string
  video_id?: number
  needs?: string[]
  criteria: Criterion[]
  feedback?: string
}

export type Drill = {
  key: string
  title: string
  instructions: string
  required?: boolean
  bpm?: number
  kb_drill?: string | null
  criteria: Criterion[]
  status: string
  done: boolean
  attempts: number
  measurable: boolean
  last_attempt: { result?: DrillResult | null } | null
}

export type Lesson = {
  key: string
  title: string
  module_key: string
  module_title: string
  objectives: string[]
  explanation: string
  key_points: string[]
  mistakes: string[]
  knowledge: string[]
  drills: Drill[]
  unlocked: boolean
  completed: boolean
  required_drills_done: boolean
  enrolled: boolean
}

export type KbEntry = { title: string; category: string; summary: string; points?: string[] }

export type LibraryVideo = { id: number; title: string | null; has_pose?: boolean }

/** ApiError that keeps the response body (the lesson-complete call lists missing drills). */
export class AcademyError extends ApiError {
  data: Record<string, unknown>
  constructor(status: number, message: string, data: Record<string, unknown>) {
    super(status, message)
    this.data = data
  }
}

async function post<T>(path: string, body: unknown = {}): Promise<T> {
  const res = await fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  let data: Record<string, unknown> = {}
  try {
    data = await res.json()
  } catch {
    /* empty or non-JSON body */
  }
  if (!res.ok) {
    const msg = data.error ?? data.detail ?? `HTTP ${res.status}`
    throw new AcademyError(res.status, typeof msg === 'string' ? msg : JSON.stringify(msg), data)
  }
  return data as T
}

const enc = encodeURIComponent

export const coursesKey = ['academy', 'courses'] as const

export const useCourses = () =>
  useQuery({ queryKey: coursesKey, queryFn: () => api<{ courses: CourseSummary[] }>('/api/academy/courses') })

export const getCourse = (course: string) => api<CourseState>(`/api/academy/courses/${enc(course)}`)
export const getLesson = (course: string, lesson: string) => api<Lesson>(`/api/academy/courses/${enc(course)}/lessons/${enc(lesson)}`)
export const enrol = (course: string) => post<CourseState>(`/api/academy/courses/${enc(course)}/enroll`)
export const completeLesson = (course: string, lesson: string) =>
  post<CourseState>(`/api/academy/lessons/${enc(course)}/${enc(lesson)}/complete`)
export const submitAttempt = (course: string, lesson: string, drill: string, body: { video_id: number; dancer: number }) =>
  post<{ attempt_id: number; result: DrillResult; progress: CourseState }>(
    `/api/academy/drills/${enc(course)}/${enc(lesson)}/${enc(drill)}/attempt`,
    body,
  )
export const selfCheck = (course: string, lesson: string, drill: string) =>
  post<{ status: string; progress: CourseState }>(`/api/academy/drills/${enc(course)}/${enc(lesson)}/${enc(drill)}/selfcheck`)

export const getKbEntry = (key: string) => api<{ entry: KbEntry }>(`/api/knowledge/entry/${enc(key)}`)

export const getLibrary = () => api<{ videos: LibraryVideo[] }>('/api/studio/library')

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))
