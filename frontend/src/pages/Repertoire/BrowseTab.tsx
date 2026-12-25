// Browse moves: the PASO move catalogue (knowledge base), filtered by text, level and family.
// "Add to library" adds a catalogue move; one already there (409) just refreshes.
import { useMemo, useState } from 'react'
import { ApiError } from '../../api/client'
import { Badge, Button, SearchInput, Spinner, toast } from '../../ui'
import { addMove, errorMessage, nice, useKbMoves, useMoves, useRefresh } from './api'

export function BrowseTab() {
  const kb = useKbMoves()
  const lib = useMoves().data
  const refresh = useRefresh()
  const [q, setQ] = useState('')
  const [level, setLevel] = useState('')
  const [family, setFamily] = useState('')

  const moves = useMemo(() => kb.data ?? [], [kb.data])
  const families = useMemo(() => [...new Set(moves.map((m) => m.family))].sort(), [moves])
  const have = new Set((lib ?? []).map((m) => m.move_key))
  const needle = q.trim().toLowerCase()
  const rows = moves.filter(
    (m) =>
      (!level || m.level === level) &&
      (!family || m.family === family) &&
      (!needle || `${m.title} ${m.summary || ''} ${(m.tags || []).join(' ')}`.toLowerCase().includes(needle)),
  )

  async function add(key: string) {
    try {
      await addMove({ move_key: key })
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) {
        toast({ tone: 'error', title: 'Could not add the move', detail: errorMessage(e) })
        return
      }
    }
    await refresh()
  }

  return (
    <div className="rep-page">
      <p className="rep-intro">The PASO move catalogue. Add moves to your library to track and practise them.</p>
      <div className="rep-row">
        <SearchInput value={q} onChange={setQ} placeholder="Search moves…" />
        <select className="input rep-select" aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">All levels</option>
          <option value="beginner">Beginner</option>
          <option value="improver">Improver</option>
          <option value="intermediate">Intermediate</option>
          <option value="advanced">Advanced</option>
        </select>
        <select className="input rep-select" aria-label="Family" value={family} onChange={(e) => setFamily(e.target.value)}>
          <option value="">All families</option>
          {families.map((f) => (
            <option key={f} value={f}>
              {nice(f)}
            </option>
          ))}
        </select>
      </div>
      {kb.isPending ? (
        <Spinner />
      ) : kb.isError ? (
        <p className="rep-empty">{errorMessage(kb.error)}</p>
      ) : rows.length ? (
        <div className="rep-grid">
          {rows.map((m) => (
            <div key={m.key} className="rep-card">
              <div className="rep-row">
                <b>{m.title}</b>
                <span className="rep-spacer" />
                <Badge>{m.level}</Badge>
              </div>
              <p className="rep-muted">
                {nice(m.family)} · {(m.style || []).join(', ')}
              </p>
              <p className="rep-small">{m.summary || ''}</p>
              <div>
                {have.has(m.key) ? (
                  <Badge tone="success">in your library</Badge>
                ) : (
                  <Button variant="primary" size="sm" onClick={() => add(m.key)}>
                    Add to library
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <p className="rep-empty">No moves match.</p>
      )}
    </div>
  )
}
