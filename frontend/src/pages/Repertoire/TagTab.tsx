// Tag videos: play one of the user's videos, mark a start and end, tag a move there (a catalogue
// move is added to the library on the way). Shows the video's tags, move suggestions from the
// movement analysis (guesses until confirmed) and similar moments in the user's other videos.
import { useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, Spinner, toast } from '../../ui'
import {
  addInstance,
  computeFeatures,
  deleteInstance,
  errorMessage,
  findSimilar,
  fmt,
  span,
  useKbMoves,
  useMoves,
  useRefresh,
  useSuggestions,
  useTags,
  useVideos,
  videoTitle,
  type Match,
  type NewInstance,
  type Suggestion,
} from './api'

type Variations =
  | { kind: 'idle' }
  | { kind: 'busy'; text: string }
  | { kind: 'done'; rows: Match[] }
  | { kind: 'error'; text: string }

const suggKey = (s: Suggestion) => `${s.move_key}@${s.start_sec}-${s.end_sec}`

export function TagTab({ initialVideo }: { initialVideo: string | null }) {
  const videos = useVideos()
  const list = videos.data ?? []
  const [videoId, setVideoId] = useState(initialVideo ?? '')
  const video = list.find((v) => String(v.id) === videoId) ?? null
  const [a, setA] = useState<number | null>(null)
  const [b, setB] = useState<number | null>(null)
  const [variations, setVariations] = useState<Variations>({ kind: 'idle' })
  const playerRef = useRef<HTMLVideoElement>(null)
  const seek = (t: number) => {
    const v = playerRef.current
    if (!v) return
    v.currentTime = t
    v.play().catch(() => {})
  }

  function chooseVideo(id: string) {
    setVideoId(id)
    setA(null)
    setB(null)
    setVariations({ kind: 'idle' })
  }

  return (
    <div className="rep-page">
      <p className="rep-intro">
        Mark where a move happens in your videos. PASO can also suggest moments from the movement analysis; suggestions are guesses until you
        confirm them.
      </p>
      <Card title="Video">
        <div className="rep-row">
          <select className="input rep-wide" aria-label="Video" value={videoId} onChange={(e) => chooseVideo(e.target.value)}>
            <option value="">Choose one of your videos…</option>
            {list.map((v) => (
              <option key={v.id} value={String(v.id)}>
                {v.title || `Video ${v.id}`}
                {v.has_pose ? '' : ' (no pose analysis)'}
              </option>
            ))}
          </select>
          {videos.isError && <span className="rep-muted">{errorMessage(videos.error)}</span>}
        </div>
        {video && (
          <TagPlayer
            key={video.id}
            playerRef={playerRef}
            videoId={video.id}
            url={video.url}
            a={a}
            b={b}
            setA={setA}
            setB={setB}
            onVariations={setVariations}
          />
        )}
      </Card>
      {video ? (
        <VideoLists key={video.id} videoId={video.id} seek={seek} variations={variations} />
      ) : (
        <>
          <div className="rep-grid-2">
            <Card title="Tags in this video">
              <p className="rep-empty">Choose a video.</p>
            </Card>
            <Card title="Suggested moves" actions={<Badge tone="warning">Suggestions</Badge>}>
              <p className="rep-empty">Choose a video.</p>
            </Card>
          </div>
          <Card title="Variations">
            <p className="rep-empty">Mark a start and end, then press “Find variations”.</p>
          </Card>
        </>
      )}
    </div>
  )
}

function TagPlayer({
  playerRef: ref,
  videoId,
  url,
  a,
  b,
  setA,
  setB,
  onVariations,
}: {
  playerRef: RefObject<HTMLVideoElement | null>
  videoId: number
  url: string | null
  a: number | null
  b: number | null
  setA: (t: number) => void
  setB: (t: number) => void
  onVariations: (v: Variations) => void
}) {
  const lib = useMoves().data ?? []
  const kb = useKbMoves().data ?? []
  const videos = useVideos().data
  const refresh = useRefresh()
  const [moveChoice, setMoveChoice] = useState('')

  const have = new Set(lib.map((m) => m.move_key))
  const catalogue = kb.filter((m) => !have.has(m.key))
  const options = [...lib.map((m) => `id:${m.id}`), ...catalogue.map((m) => `key:${m.key}`)]
  const choice = options.includes(moveChoice) ? moveChoice : (options[0] ?? '')

  const now = () => ref.current?.currentTime || 0

  async function saveTag() {
    if (a === null) return toast({ tone: 'error', title: 'Set a start time first (pause the video and press “Start = now”).' })
    if (b !== null && b <= a) return toast({ tone: 'error', title: 'The end must be after the start.' })
    if (!choice) return toast({ tone: 'error', title: 'Choose a move.' })
    const body: NewInstance = { video_id: videoId, start_sec: a, end_sec: b }
    if (choice.startsWith('id:')) body.repertoire_move_id = Number(choice.slice(3))
    else body.move_key = choice.slice(4)
    try {
      const d = await addInstance(body)
      toast(`Tagged ${d.move.name}${d.move.added_to_library ? ' (added to your library)' : ''}`)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not tag the move', detail: errorMessage(e) })
    }
  }

  async function findVariations() {
    if (a === null || b === null || b - a < 0.5) {
      return toast({ tone: 'error', title: 'Mark a start and an end at least half a second apart.' })
    }
    onVariations({ kind: 'busy', text: 'Preparing pose features…' })
    try {
      try {
        await computeFeatures(videoId)
      } catch {
        /* features may already exist; find-similar reports if they do not */
      }
      onVariations({ kind: 'busy', text: 'Searching your videos…' })
      const d = await findSimilar(videoId, { start_sec: a, end_sec: b, person_id: 0, top_k: 8 })
      const rows = (d.matches || d.results || [])
        .filter((m) => !(m.video_id === videoId && Math.abs(m.start_sec - a) < 0.5))
        .map((m) => ({ ...m, title: m.title || videoTitle(videos, m.video_id) }))
      onVariations({ kind: 'done', rows })
    } catch (e) {
      const msg = errorMessage(e)
      onVariations({
        kind: 'error',
        text: /no features/i.test(msg) ? 'This video has no pose features yet. Run the pose analysis in Studio first, then try again.' : msg,
      })
    }
  }

  return (
    <>
      <video ref={ref} className="rep-player" src={url ?? undefined} controls playsInline />
      <div className="rep-row" style={{ marginTop: 'var(--sp-3)' }}>
        <select className="input rep-select" aria-label="Move" value={choice} onChange={(e) => setMoveChoice(e.target.value)}>
          {!!lib.length && (
            <optgroup label="My library">
              {lib.map((m) => (
                <option key={m.id} value={`id:${m.id}`}>
                  {m.name}
                </option>
              ))}
            </optgroup>
          )}
          {!!catalogue.length && (
            <optgroup label="Catalogue (adds to library)">
              {catalogue.map((m) => (
                <option key={m.key} value={`key:${m.key}`}>
                  {m.title}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        <Button size="sm" onClick={() => setA(now())}>
          Start = now
        </Button>
        <span className="rep-time">{fmt(a)}</span>
        <Button size="sm" onClick={() => setB(now())}>
          End = now
        </Button>
        <span className="rep-time">{fmt(b)}</span>
        <Button variant="primary" size="sm" onClick={saveTag}>
          Tag move
        </Button>
        <Button size="sm" title="Find similar moments in your other videos" onClick={findVariations}>
          Find variations
        </Button>
      </div>
    </>
  )
}

function VideoLists({ videoId, seek, variations }: { videoId: number; seek: (t: number) => void; variations: Variations }) {
  const tags = useTags(videoId)
  const sugg = useSuggestions(videoId)
  const refresh = useRefresh()
  const [dismissed, setDismissed] = useState<Set<string>>(() => new Set())
  const dismiss = (s: Suggestion) => setDismissed((d) => new Set(d).add(suggKey(s)))

  async function removeTag(id: number) {
    try {
      await deleteInstance(id)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not remove the tag', detail: errorMessage(e) })
    }
  }

  async function confirm(s: Suggestion) {
    try {
      await addInstance({
        video_id: videoId,
        move_key: s.move_key,
        start_sec: s.start_sec,
        end_sec: s.end_sec,
        source: 'suggested',
        confidence: s.confidence,
      })
      dismiss(s)
      toast(`Tagged ${s.move_name}`)
      await refresh()
    } catch (e) {
      toast({ tone: 'error', title: 'Could not tag the move', detail: errorMessage(e) })
    }
  }

  const suggestions = (sugg.data?.suggestions ?? []).filter((s) => !dismissed.has(suggKey(s)))

  return (
    <>
      <div className="rep-grid-2">
        <Card title="Tags in this video">
          {tags.isPending ? (
            <Spinner />
          ) : tags.isError ? (
            <p className="rep-empty">{errorMessage(tags.error)}</p>
          ) : tags.data.length ? (
            <ul className="rep-list">
              {tags.data.map((t) => (
                <li key={t.id}>
                  <button type="button" className="rep-link" onClick={() => seek(t.start_sec)}>
                    {span(t.start_sec, t.end_sec)}
                  </button>{' '}
                  <b>{t.move_name}</b> {t.source === 'suggested' && <Badge>from suggestion</Badge>}{' '}
                  <Link className="rep-small" to={t.studio_url}>
                    Open in Studio
                  </Link>
                  <Button size="sm" onClick={() => removeTag(t.id)}>
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rep-empty">No moves tagged in this video yet.</p>
          )}
        </Card>
        <Card title="Suggested moves" actions={<Badge tone="warning">Suggestions</Badge>}>
          {sugg.isPending ? (
            <p className="rep-muted">Looking…</p>
          ) : sugg.isError ? (
            <p className="rep-empty">{errorMessage(sugg.error)}</p>
          ) : (
            <>
              <p className="rep-muted" style={{ margin: '0 0 var(--sp-2)' }}>
                {sugg.data.note || ''}
              </p>
              {suggestions.length ? (
                suggestions.map((s) => (
                  <div key={suggKey(s)} className="rep-card">
                    <div className="rep-row">
                      <button type="button" className="rep-link" onClick={() => seek(s.start_sec)}>
                        {fmt(s.start_sec)}–{fmt(s.end_sec)}
                      </button>
                      <b>{s.move_name}</b>
                      <Badge>{Math.round(s.confidence * 100)}% guess</Badge>
                      <span className="rep-spacer" />
                      <Button variant="primary" size="sm" onClick={() => confirm(s)}>
                        Confirm
                      </Button>
                      <Button size="sm" onClick={() => dismiss(s)}>
                        Dismiss
                      </Button>
                    </div>
                    <p className="rep-muted">
                      {s.reason}
                      {s.role ? ` · ${s.role}` : ''}
                    </p>
                  </div>
                ))
              ) : (
                <p className="rep-empty">No suggestions for this video.</p>
              )}
            </>
          )}
        </Card>
      </div>
      <Card title="Variations">
        <VariationList state={variations} />
      </Card>
    </>
  )
}

function VariationList({ state }: { state: Variations }) {
  if (state.kind === 'idle') return <p className="rep-empty">Mark a start and end, then press “Find variations”.</p>
  if (state.kind === 'busy') return <p className="rep-muted">{state.text}</p>
  if (state.kind === 'error') return <p className="rep-empty">{state.text}</p>
  if (!state.rows.length) return <p className="rep-empty">No similar moments found in your other analysed videos.</p>
  return (
    <>
      <ul className="rep-list">
        {state.rows.map((m, i) => (
          <li key={i}>
            <Link to={`/studio?open=${m.video_id}&a=${m.start_sec.toFixed(2)}&b=${m.end_sec.toFixed(2)}`}>
              {m.title} · {fmt(m.start_sec)}–{fmt(m.end_sec)}
            </Link>{' '}
            {m.score !== null && m.score !== undefined && <Badge>{Math.round(m.score)}% similar</Badge>}
          </li>
        ))}
      </ul>
      <p className="rep-muted">Similarity compares pose shapes over time; it is an estimate, not a move recognition.</p>
    </>
  )
}
