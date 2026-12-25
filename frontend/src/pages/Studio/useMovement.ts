// Movement analysis state for one player: GET /api/videos/<id>/movement (loaded once, when the
// Movement tab first opens), the overlay toggles drawn on the pose canvas, and the JSON exports.
import { useCallback, useRef, useState, type RefObject } from 'react'
import { api } from '../../api/client'
import { statusNote, type MovementData, type Overlays } from './movement'

const aspectOf = (v: HTMLVideoElement | null) => (v && v.videoWidth && v.videoHeight ? (v.videoWidth / v.videoHeight).toFixed(4) : '')

export type MovementState = {
  data: MovementData | null
  status: string
  loading: boolean
  load: () => void
  overlays: Overlays
  setOverlay: (name: keyof Overlays, on: boolean) => void
  exportAnalysis: (llm: boolean) => void
}

/** Loads GET /api/videos/<id>/movement once (on first opening the tab) and holds the overlay toggles. */
export function useMovement(videoId: number, videoRef: RefObject<HTMLVideoElement | null>): MovementState {
  const [data, setData] = useState<MovementData | null>(null)
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)
  const [overlays, setOverlays] = useState<Overlays>({ feet: false, hip: false, events: true })
  const busy = useRef(false)

  const load = useCallback(() => {
    if (data || busy.current) return
    busy.current = true
    setLoading(true)
    setStatus('Analysing movement…')
    const aspect = aspectOf(videoRef.current)
    api<MovementData>(`/api/videos/${videoId}/movement${aspect ? `?aspect=${aspect}` : ''}`)
      .then((d) => {
        setStatus(statusNote(d))
        setData(d)
      })
      .catch((err: { status?: number }) =>
        setStatus(err?.status ? 'Movement analysis is not available for this video.' : 'Could not load movement analysis.'),
      )
      .finally(() => {
        busy.current = false
        setLoading(false)
      })
  }, [data, videoId, videoRef])

  const setOverlay = useCallback((name: keyof Overlays, on: boolean) => setOverlays((o) => ({ ...o, [name]: on })), [])

  const exportAnalysis = useCallback(
    (llm: boolean) => {
      const params = new URLSearchParams({ download: '1' })
      const aspect = aspectOf(videoRef.current)
      if (aspect) params.set('aspect', aspect)
      if (llm) params.set('format', 'llm')
      window.location.href = `/api/videos/${videoId}/movement?${params.toString()}`
    },
    [videoId, videoRef],
  )

  return { data, status, loading, load, overlays, setOverlay, exportAnalysis }
}

