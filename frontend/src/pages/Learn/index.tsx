// Learn: Musicality, Coach, Repertoire, Arena, Pulse, Progress and Academy under one page (/learn/<section>).
// The sections are listed in a right sidebar, grouped by purpose; each section's own sub-tabs stay in the
// top bar. On narrow screens the sidebar becomes a dropdown above the page.
import { Activity, BookOpen, GraduationCap, MessageSquare, Music, TrendingUp, Trophy } from 'lucide-react'
import { lazy, Suspense, type ComponentType, type ReactNode } from 'react'
import { Navigate, NavLink, useLocation, useNavigate, useParams } from 'react-router-dom'
import './learn.css'

type Section = { key: string; label: string; icon: ReactNode; Page: ComponentType }

const GROUPS: { title: string; sections: Section[] }[] = [
  {
    title: 'Practice',
    sections: [
      { key: 'musicality', label: 'Musicality', icon: <Music />, Page: lazy(() => import('../Musicality')) },
      { key: 'repertoire', label: 'Repertoire', icon: <BookOpen />, Page: lazy(() => import('../Repertoire')) },
      { key: 'arena', label: 'Arena', icon: <Trophy />, Page: lazy(() => import('../Arena')) },
    ],
  },
  {
    title: 'Guidance',
    sections: [
      { key: 'coach', label: 'Coach', icon: <MessageSquare />, Page: lazy(() => import('../Coach')) },
      { key: 'academy', label: 'Academy', icon: <GraduationCap />, Page: lazy(() => import('../Academy')) },
    ],
  },
  {
    title: 'Insights',
    sections: [
      { key: 'progress', label: 'Progress', icon: <TrendingUp />, Page: lazy(() => import('../Progress')) },
      { key: 'pulse', label: 'Pulse', icon: <Activity />, Page: lazy(() => import('../Pulse')) },
    ],
  },
]
const SECTIONS = GROUPS.flatMap((g) => g.sections)
export type SectionKey = 'musicality' | 'coach' | 'repertoire' | 'arena' | 'pulse' | 'progress' | 'academy'

export default function Learn() {
  const { section } = useParams()
  const navigate = useNavigate()
  const current = SECTIONS.find((s) => s.key === section)
  if (!current) return <Navigate to="/learn/musicality" replace />
  const { Page } = current
  return (
    <div className="learn">
      <select
        className="input learn__picker"
        aria-label="Learn section"
        value={current.key}
        onChange={(e) => navigate(`/learn/${e.target.value}`)}
      >
        {GROUPS.map((g) => (
          <optgroup key={g.title} label={g.title}>
            {g.sections.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      <div className="learn__page">
        <Suspense fallback={null}>
          <Page key={current.key} />
        </Suspense>
      </div>
      <nav className="learn__rail" aria-label="Learn sections">
        {GROUPS.map((g) => (
          <div key={g.title} className="learn__group">
            <div className="learn__group-title">{g.title}</div>
            {g.sections.map((s) => (
              <NavLink key={s.key} to={`/learn/${s.key}`} className="learn__link">
                {s.icon}
                <span>{s.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
    </div>
  )
}

/** Old top-level links (/coach, /musicality, ...) land on their Learn section with the query kept. */
export function ToLearn({ section }: { section: SectionKey }) {
  const { search, hash } = useLocation()
  return <Navigate to={`/learn/${section}${search}${hash}`} replace />
}
