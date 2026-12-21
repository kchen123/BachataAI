// Start a pose analysis: how many dancers → (two dancers) detect people in the first frame and
// mark who leads and who follows → the page posts /analyze with those roles.
import { User, Users } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button, Modal, Spinner } from '../../ui'
import { detectPersons, type AnalyzeBody, type DetectedPerson, type Role, type Video } from './api'

/** Same sampling as before the migration: every 2nd frame at 640 px. */
const DEFAULTS = { sample_every_n: 2, resolution: 640 }

type Step =
  | { kind: 'count' }
  | { kind: 'detecting' }
  | { kind: 'label'; persons: DetectedPerson[] }
  | { kind: 'error'; message: string }

export function AnalyzeDialog({
  video,
  onStart,
  onClose,
}: {
  video: Video
  /** Post the analysis (the page closes the player and shows progress on the video). */
  onStart: (body: AnalyzeBody) => void
  onClose: () => void
}) {
  const [step, setStep] = useState<Step>({ kind: 'count' })
  const [roles, setRoles] = useState<Record<string, Role>>({})
  const [aspect, setAspect] = useState(16 / 9)

  // Ignore a detection that finishes after the dialog closed
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  async function pick(count: 1 | 2) {
    if (count === 1) {
      onStart({ ...DEFAULTS, max_persons: 1 })
      return
    }
    setStep({ kind: 'detecting' })
    try {
      const { persons } = await detectPersons(video.id)
      if (!alive.current) return
      if (persons.length < 2) {
        setStep({ kind: 'error', message: persons.length ? 'Only one person was found in the first frame.' : 'No one was found in the first frame.' })
        return
      }
      setRoles({})
      setStep({ kind: 'label', persons })
    } catch (err) {
      if (alive.current) setStep({ kind: 'error', message: (err as Error).message })
    }
  }

  function cycle(i: number) {
    const key = String(i)
    setRoles((r) => {
      const next = { ...r }
      const cur = r[key]
      const role: Role | undefined = cur === undefined ? (Object.values(r).includes('lead') ? 'follow' : 'lead') : cur === 'lead' ? 'follow' : undefined
      // One lead and one follow: taking a role takes it from whoever had it
      for (const k of Object.keys(next)) if (role && next[k] === role) delete next[k]
      if (role) next[key] = role
      else delete next[key]
      return next
    })
  }

  const labelled = Object.values(roles)
  const ready = labelled.includes('lead') && labelled.includes('follow')
  const withoutLabels = () => onStart({ ...DEFAULTS, max_persons: 2 })

  if (step.kind === 'count' || step.kind === 'detecting') {
    return (
      <Modal size="sm" closeOnBackdrop={step.kind === 'count'} title="How many dancers?" onClose={onClose}>
        {step.kind === 'detecting' ? (
          <div className="studio-analyze__busy">
            <Spinner />
            <span className="muted">Finding dancers in the first frame…</span>
          </div>
        ) : (
          <div className="studio-analyze__count">
            <button type="button" className="studio-analyze__choice" onClick={() => pick(1)}>
              <User />
              <span className="studio-analyze__choice-title">1 dancer</span>
              <span className="muted">Solo practice</span>
            </button>
            <button type="button" className="studio-analyze__choice" onClick={() => pick(2)} autoFocus>
              <Users />
              <span className="studio-analyze__choice-title">2 dancers</span>
              <span className="muted">Lead and follow</span>
            </button>
          </div>
        )}
      </Modal>
    )
  }

  if (step.kind === 'error') {
    return (
      <Modal
        size="sm"
        title="Couldn’t find the dancers"
        onClose={onClose}
        footer={
          <>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={() => pick(2)}>Try again</Button>
            <Button variant="primary" onClick={withoutLabels}>
              Analyze without roles
            </Button>
          </>
        }
      >
        <p className="form-error" role="alert">
          {step.message}
        </p>
        <p className="muted studio-analyze__hint">
          You can still analyze: the two largest people are tracked, and lead and follow are coloured by position.
        </p>
      </Modal>
    )
  }

  return (
    <Modal
      size="md"
      title="Who leads?"
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={withoutLabels}>
            Skip roles
          </Button>
          <Button variant="primary" disabled={!ready} onClick={() => onStart({ ...DEFAULTS, max_persons: 2, person_roles: roles })}>
            Start analysis
          </Button>
        </>
      }
    >
      <p className="muted studio-analyze__hint">Click a dancer to mark the lead, then the follow. Click again to change.</p>
      <div className="studio-analyze__frame" style={{ aspectRatio: String(aspect) }}>
        <video
          className="studio-analyze__video"
          src={video.gcs_url ? `${video.gcs_url}#t=0.001` : undefined}
          muted
          playsInline
          preload="auto"
          onLoadedMetadata={(e) => {
            const v = e.currentTarget
            if (v.videoWidth && v.videoHeight) setAspect(v.videoWidth / v.videoHeight)
          }}
        />
        {step.persons.map((p, i) => {
          const role = roles[String(i)]
          return (
            <button
              key={i}
              type="button"
              className={`studio-analyze__box${role ? ` is-${role}` : ''}`}
              style={{
                left: `${p.x1 * 100}%`,
                top: `${p.y1 * 100}%`,
                width: `${(p.x2 - p.x1) * 100}%`,
                height: `${(p.y2 - p.y1) * 100}%`,
              }}
              aria-label={`Person ${i + 1}${role ? `, ${role}` : ''}`}
              aria-pressed={!!role}
              onClick={() => cycle(i)}
            >
              <span className="studio-analyze__tag">{role ? (role === 'lead' ? 'Lead' : 'Follow') : `Person ${i + 1}`}</span>
            </button>
          )
        })}
      </div>
    </Modal>
  )
}
