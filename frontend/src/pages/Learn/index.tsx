// Learn: Musicality, Coach, Repertoire, Arena, Pulse, Progress and Academy under one page, one tab each (/learn/<section>).
// Each section is still its own page module; its own sub-tabs stay in the top bar.
import { lazy, Suspense } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Tabs } from '../../ui'
import './learn.css'

const Musicality = lazy(() => import('../Musicality'))
const Coach = lazy(() => import('../Coach'))
const Repertoire = lazy(() => import('../Repertoire'))
const Arena = lazy(() => import('../Arena'))
const Pulse = lazy(() => import('../Pulse'))
const Progress = lazy(() => import('../Progress'))
const Academy = lazy(() => import('../Academy'))

export const LEARN_SECTIONS = [
  { key: 'musicality', label: 'Musicality', Page: Musicality },
  { key: 'coach', label: 'Coach', Page: Coach },
  { key: 'repertoire', label: 'Repertoire', Page: Repertoire },
  { key: 'arena', label: 'Arena', Page: Arena },
  { key: 'pulse', label: 'Pulse', Page: Pulse },
  { key: 'progress', label: 'Progress', Page: Progress },
  { key: 'academy', label: 'Academy', Page: Academy },
] as const
type SectionKey = (typeof LEARN_SECTIONS)[number]['key']

export default function Learn() {
  const { section } = useParams()
  const navigate = useNavigate()
  const current = LEARN_SECTIONS.find((s) => s.key === section)
  if (!current) return <Navigate to="/learn/musicality" replace />
  const { Page } = current
  return (
    <div className="learn">
      <div className="learn__sections">
        <Tabs<SectionKey>
          value={current.key}
          onChange={(k) => navigate(`/learn/${k}`)}
          items={LEARN_SECTIONS.map((s) => ({ key: s.key, label: s.label }))}
        />
      </div>
      <Suspense fallback={null}>
        <Page key={current.key} />
      </Suspense>
    </div>
  )
}

/** Old top-level links (/coach, /musicality, ...) land on their Learn tab with the query kept. */
export function ToLearn({ section }: { section: SectionKey }) {
  const { search, hash } = useLocation()
  return <Navigate to={`/learn/${section}${search}${hash}`} replace />
}
