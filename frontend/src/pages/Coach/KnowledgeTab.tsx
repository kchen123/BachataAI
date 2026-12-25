// Knowledge: search PASO's bachata knowledge base and read an entry (the coach cites these entries).
import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Badge, Button, Empty, SearchInput, Spinner } from '../../ui'
import { getKbEntry, KB_CATEGORIES, searchKb } from './api'

export function KnowledgeTab({ entryKey, onOpen }: { entryKey: string | null; onOpen: (key: string) => void }) {
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')
  // The search that ran (the form only runs it on Search / Enter)
  const [query, setQuery] = useState({ q: '', cat: '' })
  const results = useQuery({ queryKey: ['coach', 'kb', query], queryFn: () => searchKb(query.q, query.cat) })
  const entry = useQuery({
    queryKey: ['coach', 'kb-entry', entryKey],
    queryFn: () => getKbEntry(entryKey!),
    enabled: !!entryKey,
    retry: false,
  })

  function submit(e: FormEvent) {
    e.preventDefault()
    setQuery({ q: q.trim(), cat })
  }

  const rows = results.data ?? []
  const e = entry.data?.entry
  const related = entry.data?.related ?? []
  const list = (label: string, xs?: string[]) =>
    xs && xs.length ? (
      <>
        <dt>{label}</dt>
        <dd>{xs.join(', ')}</dd>
      </>
    ) : null

  return (
    <div className="coach-stack">
      <p className="coach-intro">
        PASO's bachata knowledge base: moves, technique, common errors, drills, musicality and styles. Original PASO content; the
        coach cites these entries.
      </p>
      <form className="coach-row" onSubmit={submit}>
        <SearchInput value={q} onChange={setQ} placeholder="Search, e.g. cross body lead, late steps, breaks" />
        <select className="input" value={cat} onChange={(ev) => setCat(ev.target.value)} aria-label="Category">
          <option value="">All categories</option>
          {KB_CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <Button variant="primary" size="sm" type="submit">
          Search
        </Button>
      </form>
      <div className="coach-kb">
        <div className="table-wrap">
          <table className="table table--clickable">
            <tbody>
              {results.isPending ? (
                <tr>
                  <td className="coach-empty-row">Loading…</td>
                </tr>
              ) : !rows.length ? (
                <tr>
                  <td className="coach-empty-row">Nothing found.</td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.key} className={r.key === entryKey ? 'coach-row--active' : undefined} onClick={() => onOpen(r.key)}>
                    <td>{r.title}</td>
                    <td>
                      <Badge>{r.category}</Badge>
                    </td>
                    <td className="coach-muted">{r.summary}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="coach-card coach-entry">
          {!entryKey ? (
            <Empty>Choose an entry.</Empty>
          ) : entry.isPending ? (
            <Spinner />
          ) : !e ? (
            <Empty>Choose an entry.</Empty>
          ) : (
            <>
              <h3 className="coach-entry__title">{e.title}</h3>
              <div className="coach-row">
                <Badge>{e.category}</Badge>
                {e.level && <Badge>{e.level}</Badge>}
              </div>
              <p className="coach-p">{e.summary}</p>
              {(e.points || []).length > 0 && (
                <ul className="coach-list">
                  {e.points!.map((p, i) => (
                    <li key={i}>{p}</li>
                  ))}
                </ul>
              )}
              <dl className="coach-kv">
                {list('Styles', e.style)}
                {list('Roles', e.roles)}
                {list('Skills', e.skills)}
                {e.measure && (
                  <>
                    <dt>PASO measures</dt>
                    <dd>
                      {e.measure.metric || e.measure.skill}
                      {e.measure.target != null ? ` (target ${e.measure.target})` : ''}
                    </dd>
                  </>
                )}
              </dl>
              {related.length > 0 && (
                <>
                  <h4 className="coach-h4">Related</h4>
                  <div className="coach-chips">
                    {related.map((x) => (
                      <button key={x.key} type="button" className="coach-chip" onClick={() => onOpen(x.key)}>
                        {x.title}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
