// Learn: core bachata musicality ideas from the PASO knowledge base (loaded when the tab first opens).
import { useQuery } from '@tanstack/react-query'
import { Empty, Spinner } from '../../ui'
import { getMusicalityConcepts } from './api'

export function LearnTab() {
  const q = useQuery({ queryKey: ['musicality', 'learn'], queryFn: getMusicalityConcepts, retry: false })
  if (q.isPending) return <Spinner />
  if (q.isError) return <Empty>The knowledge base is not available.</Empty>
  return (
    <div className="mus-stack">
      <p className="mus-intro">Core bachata musicality ideas from the PASO knowledge base (original PASO content).</p>
      <div className="mus-cards">
        {q.data.map((e) => (
          <div key={e.key} className="mus-card">
            <h4>{e.title}</h4>
            <div>{e.summary}</div>
            {(e.points || []).length > 0 && (
              <ul className="mus-list">
                {e.points!.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
