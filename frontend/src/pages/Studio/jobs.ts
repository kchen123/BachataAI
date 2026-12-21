// Running pose analyses shown on the video entries: start, poll /progress, cancel, and pick up
// runs that were already going when the page opened.
import { useCallback, useEffect, useRef, useState } from 'react'
import { getProgress } from './api'

export type JobStatus = 'running' | 'done' | 'error' | 'cancelled' | 'idle'
export type Job = {
  status: JobStatus
  /** Highest percentage seen: progress never goes backwards. */
  percent: number
  startedAt: number
  /** "Running 42% — 3m 5s left", "Starting GPU…", "Done"… */
  text: string
}

const TERMINAL = ['done', 'error', 'cancelled', 'idle']

function eta(startedAt: number, pct: number) {
  const elapsed = (Date.now() - startedAt) / 1000
  const remaining = Math.round((elapsed / pct) * (100 - pct))
  const min = Math.floor(remaining / 60)
  const sec = remaining % 60
  return min > 0 ? `${min}m ${sec}s` : `${sec}s`
}

const finalText: Record<string, string> = { done: 'Done', error: 'Error', cancelled: 'Cancelled', idle: '' }

export function useAnalysisJobs({ pollMs, onFinished }: { pollMs: number; onFinished: (videoId: number, status: JobStatus) => void }) {
  const [jobs, setJobs] = useState<Record<number, Job>>({})
  const checked = useRef(new Set<number>())
  const finishedRef = useRef(onFinished)
  const jobsRef = useRef(jobs)
  useEffect(() => {
    finishedRef.current = onFinished
    jobsRef.current = jobs
  })

  /** Show the final state for a moment (5 s when done, 2 s otherwise), then drop the job. */
  const finish = useCallback((id: number, status: JobStatus) => {
    setJobs((js) => (js[id] ? { ...js, [id]: { ...js[id], status, text: finalText[status] ?? '' } } : js))
    setTimeout(
      () => setJobs((js) => {
        if (!js[id] || js[id].status !== status) return js
        const next = { ...js }
        delete next[id]
        return next
      }),
      status === 'done' ? 5000 : 2000,
    )
    finishedRef.current(id, status)
  }, [])

  const poll = useCallback(
    async (id: number) => {
      let p
      try {
        p = await getProgress(id)
      } catch {
        return
      }
      if (TERMINAL.includes(p.status)) {
        if (jobsRef.current[id]?.status === 'running') finish(id, p.status as JobStatus)
        return
      }
      setJobs((js) => {
        const job = js[id]
        if (!job || job.status !== 'running') return js // cancelled meanwhile
        const percent = Math.max(job.percent, p.percent ?? 0)
        const text = percent > 0 ? `Running ${percent}% — ${eta(job.startedAt, percent)} left` : 'Starting GPU…'
        return { ...js, [id]: { ...job, percent, text } }
      })
    },
    [finish],
  )

  // One interval per running job
  const running = Object.entries(jobs)
    .filter(([, j]) => j.status === 'running')
    .map(([id]) => Number(id))
  const runningKey = running.join(',')
  useEffect(() => {
    if (!runningKey) return
    const timers = runningKey.split(',').map((id) => setInterval(() => poll(Number(id)), pollMs))
    return () => timers.forEach(clearInterval)
  }, [runningKey, pollMs, poll])

  const start = useCallback((id: number) => {
    checked.current.add(id)
    setJobs((js) => ({ ...js, [id]: { status: 'running', percent: 0, startedAt: Date.now(), text: 'Running…' } }))
  }, [])

  /** Stop showing a job without the final-state message (the POST to start it failed). */
  const drop = useCallback((id: number) => {
    setJobs((js) => {
      const next = { ...js }
      delete next[id]
      return next
    })
  }, [])

  /** Ask once per video whether an analysis is already running (e.g. started before a reload). */
  const resume = useCallback((ids: number[]) => {
    for (const id of ids) {
      if (checked.current.has(id)) continue
      checked.current.add(id)
      getProgress(id)
        .then((p) => {
          if (p.status === 'running') setJobs((js) => (js[id] ? js : { ...js, [id]: { status: 'running', percent: 0, startedAt: Date.now(), text: 'Running…' } }))
        })
        .catch(() => {})
    }
  }, [])

  return { jobs, start, finish, drop, resume }
}
