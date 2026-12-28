// Public landing page at "/": marketing copy and pricing for logged-out visitors.
// Logged-in users go straight to the studio (the old Flask route did the same).
import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowRight, Clock, Monitor, Users } from 'lucide-react'
import { Navigate, Link } from 'react-router-dom'
import { useSession } from '../../api/auth'
import { api } from '../../api/client'
import { Backdrop, Reveal, TiltCard } from './effects'
import { OrbitMark } from '../../layout/PasoMark'
import './landing.css'

type Price = number | string | null

export type PublicTier = {
  id: number
  name: string
  month_rev: Price
  year_rev: Price
  /** Not sent by /api/tiers/public yet; rendered when present (tiers.metadata JSONB). */
  metadata?: { minutes?: number; description?: string; features?: string[] } | null
}

const STEPS = [
  {
    title: 'Upload',
    desc: 'Drop any practice video into your studio. Phone footage, studio cameras, competition clips.',
  },
  {
    title: 'Analyse',
    desc: 'Pose detection maps every joint, frame by frame. See your skeleton, weight shifts, and timing in real time.',
  },
  {
    title: 'Improve',
    desc: 'Score your movement, track progress over weeks, and know exactly what to work on next.',
  },
]

const FEATURES = [
  {
    icon: Users,
    title: 'Pose Detection',
    desc: 'Frame-by-frame skeletal tracking maps every joint in your body. Overlay it on your video to see exactly how you move.',
  },
  {
    icon: Activity,
    title: 'Analysis',
    desc: 'AI-powered movement analysis compares your dancing against reference performances. Get detailed feedback on technique, timing, and style.',
  },
  {
    icon: Clock,
    title: 'Weight Shift & Timing',
    desc: "Visualise where your weight sits on every beat. See speed graphs and body mechanics that you can't catch in a mirror.",
  },
  {
    icon: Monitor,
    title: 'Body Focus',
    desc: 'Isolate upper body, lower body, or full body to drill into the details that matter for each move.',
  },
]

function toNumber(v: Price): number {
  const n = typeof v === 'string' ? Number.parseFloat(v) : (v ?? 0)
  return Number.isFinite(n) ? n : 0
}

/** "$19.99", "$20" (cents only when there are any). */
function money(n: number) {
  return `$${Number.isInteger(n) ? n : n.toFixed(2)}`
}

export default function Landing() {
  const session = useSession()

  if (session.isPending) return null
  if (session.data?.logged_in) return <Navigate to="/files" replace />

  return (
    <div className="landing">
      <Backdrop />

      <header className="landing__top">
        <Link to="/" className="landing__brand" aria-label="PASO home">
          <span className="landing__brand-mark" aria-hidden="true">
            <OrbitMark size={28} />
          </span>
          PASO
        </Link>
        <Link to="/login" className="landing__btn landing__btn--ghost">
          Sign In
        </Link>
      </header>

      <main className="landing__main">
        <Reveal className="landing__section landing__hero">
          <div className="landing__logo" aria-hidden="true">
            <span className="landing__logo-ring" />
            <span className="landing__logo-ring landing__logo-ring--outer" />
            <span className="landing__logo-disc">
              <OrbitMark size={72} className="landing__logo-mark" />
            </span>
          </div>
          <h1 className="landing__title">Paso</h1>
          <p className="landing__tagline">See Your Dance Differently.</p>
          <p className="landing__tagline-sub">Upload. Analyse. Improve.</p>
          <Link to="/login" className="landing__btn landing__btn--primary landing__cta">
            Get started <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </Reveal>

        <div className="landing__divider" />

        <Reveal className="landing__section">
          <p className="landing__label">How it works</p>
          <h2 className="landing__heading">Three steps to better movement</h2>
          <div className="landing__steps">
            {STEPS.map((s, i) => (
              <TiltCard key={s.title} className="landing__step">
                <div className="landing__step-num">{String(i + 1).padStart(2, '0')}</div>
                <h3 className="landing__card-title">{s.title}</h3>
                <p className="landing__step-desc">{s.desc}</p>
              </TiltCard>
            ))}
          </div>
        </Reveal>

        <div className="landing__divider" />

        <Reveal className="landing__section">
          <p className="landing__label">Features</p>
          <h2 className="landing__heading">Built for dancers who want to get better</h2>
          <div className="landing__features">
            {FEATURES.map(({ icon: Icon, title, desc }) => (
              <TiltCard key={title} className="landing__feature">
                <div className="landing__feature-icon">
                  <Icon size={20} aria-hidden="true" />
                </div>
                <div className="landing__feature-body">
                  <h3 className="landing__card-title">{title}</h3>
                  <p className="landing__feature-desc">{desc}</p>
                </div>
              </TiltCard>
            ))}
          </div>
        </Reveal>

        <div className="landing__divider" />

        <Reveal className="landing__section">
          <p className="landing__label">Pricing</p>
          <h2 className="landing__heading">A plan for every dancer</h2>
          <Pricing />
        </Reveal>
      </main>
    </div>
  )
}

function Pricing() {
  const tiers = useQuery({
    queryKey: ['tiers', 'public'],
    queryFn: () => api<PublicTier[]>('/api/tiers/public'),
    staleTime: 5 * 60_000,
  })

  if (tiers.isError) return <p className="landing__note">Pricing is unavailable right now.</p>
  if (tiers.isPending) {
    return (
      <div className="landing__tiers" aria-busy="true">
        {[0, 1, 2].map((i) => (
          <div key={i} className="landing__card landing__tier landing__tier--skeleton" />
        ))}
      </div>
    )
  }

  return (
    <div className="landing__tiers">
      {tiers.data.map((t) => (
        <TierCard key={t.id} tier={t} />
      ))}
    </div>
  )
}

function TierCard({ tier }: { tier: PublicTier }) {
  const month = toNumber(tier.month_rev)
  const year = toNumber(tier.year_rev)
  const meta = tier.metadata ?? {}
  const features = meta.features ?? []

  return (
    <TiltCard className="landing__tier">
      <h3 className="landing__tier-name">{tier.name}</h3>
      {month === 0 ? (
        <div className="landing__tier-price">$0</div>
      ) : (
        <div className="landing__tier-price">
          {money(month)} <span>/ mo</span>
        </div>
      )}
      <p className="landing__tier-annual">{month !== 0 && year ? `or ${money(Math.trunc(year))} / year` : null}</p>
      <div className="landing__tier-rule" />
      {meta.minutes != null && <p className="landing__tier-minutes">{meta.minutes} min / month</p>}
      <p className="landing__tier-desc">{meta.description ?? ''}</p>
      {features.length > 0 && (
        <ul className="landing__tier-features">
          {features.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      <Link to="/login" className="landing__btn landing__btn--secondary landing__tier-cta">
        Get started
      </Link>
    </TiltCard>
  )
}
