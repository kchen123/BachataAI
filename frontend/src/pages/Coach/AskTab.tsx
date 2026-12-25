// Ask: conversations with PASO Coach, optionally about one video (and a moment in it). Answers show what
// they were grounded on: the analysis facts, the moment, knowledge entries, and model cost when paid.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useImperativeHandle, useRef, useState, type ReactNode, type Ref } from 'react'
import { Link } from 'react-router-dom'
import { Button, Card, ConfirmDialog } from '../../ui'
import {
  askCoach,
  createThread,
  deleteThread,
  getThread,
  studioUrl,
  threadsKey,
  usd,
  useLibrary,
  useThreads,
  type Message,
  type Thread,
} from './api'

export type AskHandle = {
  /** New conversation about a video, with the question sent straight away. */
  askAbout: (videoId: number, question: string) => Promise<void>
}

type ChatItem = Message & { pending?: boolean }

export function AskTab({
  ref,
  presetVideo,
  presetT,
  onKb,
}: {
  ref?: Ref<AskHandle>
  presetVideo: string
  /** ?t= with ?video=: start a conversation about that moment straight away. */
  presetT: number | null
  onKb: (key: string) => void
}) {
  const qc = useQueryClient()
  const library = useLibrary()
  const threads = useThreads()
  const lib = library.data ?? []
  const [video, setVideo] = useState(presetVideo)
  const [text, setText] = useState('')
  const [tSec, setTSec] = useState(presetT != null ? presetT.toFixed(1) : '')
  const [cur, setCur] = useState<Thread | null>(null)
  const [chat, setChat] = useState<ChatItem[]>([])
  const [confirmDel, setConfirmDel] = useState(false)
  const chatRef = useRef<HTMLDivElement>(null)
  const curRef = useRef<Thread | null>(null)

  const refreshThreads = () => qc.invalidateQueries({ queryKey: threadsKey })

  useEffect(() => {
    const el = chatRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [chat])

  async function openThread(id: number) {
    let d: { thread: Thread; messages: Message[] }
    try {
      d = await getThread(id)
    } catch {
      return
    }
    curRef.current = d.thread
    setCur(d.thread)
    setChat(d.messages)
    void refreshThreads()
  }

  async function newThread(vid = video) {
    let t: Thread
    try {
      t = await createThread(vid ? Number(vid) : null)
    } catch {
      return
    }
    await openThread(t.id)
  }

  async function send(question = text) {
    const q = question.trim()
    if (!q) return
    if (!curRef.current) await newThread()
    const thread = curRef.current
    if (!thread) return
    setText('')
    const t = tSec.trim()
    setChat((c) => [...c, { role: 'user', content: q }, { role: 'assistant', content: 'Thinking…', pending: true }])
    try {
      await askCoach(thread.id, q, t ? Number(t) : undefined)
    } catch {
      setChat((c) => c.map((m) => (m.pending ? { ...m, content: 'Something went wrong. Try again.' } : m)))
      return
    }
    await openThread(thread.id)
  }

  useImperativeHandle(ref, () => ({
    askAbout: async (videoId, question) => {
      const vid = String(videoId)
      setVideo(vid)
      curRef.current = null
      await newThread(vid)
      await send(question)
    },
  }))

  const started = useRef(false)
  useEffect(() => {
    if (started.current || presetT == null || !presetVideo) return
    started.current = true
    void newThread(presetVideo)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once for the ?video=&t= preset
  }, [presetT, presetVideo])

  async function remove() {
    if (!cur) return
    await deleteThread(cur.id)
    curRef.current = null
    setCur(null)
    setChat([])
    void refreshThreads()
  }

  const v = cur ? lib.find((x) => x.id === cur.video_id) : undefined
  const list = threads.data ?? []

  return (
    <div className="coach-ask">
      <Card title="Conversations">
        <div className="coach-threads">
          <select className="input" value={video} onChange={(e) => setVideo(e.target.value)} aria-label="Video">
            <option value="">No video (general questions)</option>
            {lib.map((x) => (
              <option key={x.id} value={x.id}>
                #{x.id} {x.title}
                {x.has_pose ? '' : ' (no pose yet)'}
              </option>
            ))}
          </select>
          <div>
            <Button variant="primary" size="sm" onClick={() => newThread()}>
              New conversation
            </Button>
          </div>
          <div className="coach-thread-list">
            {threads.isPending ? (
              <div className="coach-empty">Loading…</div>
            ) : !list.length ? (
              <div className="coach-empty">No conversations yet.</div>
            ) : (
              list.map((x) => (
                <button
                  key={x.id}
                  type="button"
                  className={`coach-thread${cur?.id === x.id ? ' coach-thread--active' : ''}`}
                  onClick={() => openThread(x.id)}
                >
                  {cur?.id === x.id ? '▸ ' : ''}
                  {x.title}
                </button>
              ))
            )}
          </div>
        </div>
      </Card>

      <Card
        title={cur ? cur.title : 'Ask PASO Coach'}
        actions={
          <span className="coach-row">
            <span className="coach-muted">
              {cur &&
                (v ? (
                  <>
                    About{' '}
                    <Link to={studioUrl(v.id)}>
                      #{v.id} {v.title}
                    </Link>
                  </>
                ) : (
                  'General'
                ))}
            </span>
            {cur && (
              <Button size="sm" onClick={() => setConfirmDel(true)}>
                Delete
              </Button>
            )}
          </span>
        }
      >
        <div className="coach-chat" ref={chatRef}>
          {!chat.length ? (
            <div className="coach-empty">
              {cur
                ? 'Ask about timing, breaks, a skill, a move or what to practise.'
                : 'Start a conversation. Choose a video first to ask about your own dancing: timing, breaks, a skill, a move, or what to practise.'}
            </div>
          ) : (
            chat.map((m, i) => (
              <div key={m.id ?? `p${i}`} className={`coach-msg coach-msg--${m.role === 'user' ? 'user' : 'assistant'}${m.pending ? ' coach-msg--pending' : ''}`}>
                {m.content}
                {m.role === 'assistant' && !m.pending && (
                  <span className="coach-msg__meta">
                    <MessageMeta m={m} videoId={cur?.video_id ?? null} onKb={onKb} />
                  </span>
                )}
              </div>
            ))
          )}
        </div>
        <div className="coach-chat-input">
          <textarea
            className="input coach-textarea"
            value={text}
            placeholder="e.g. Am I on time? Which breaks did I miss? What should I practise this week?"
            aria-label="Question"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void send()
              }
            }}
          />
          <div className="coach-chat-side">
            <input
              className="input coach-tsec"
              value={tSec}
              placeholder="at sec"
              title="Optional: a moment in the video (seconds)"
              aria-label="Moment in the video (seconds)"
              onChange={(e) => setTSec(e.target.value)}
            />
            <Button variant="primary" size="sm" onClick={() => send()}>
              Ask
            </Button>
          </div>
        </div>
      </Card>

      {confirmDel && (
        <ConfirmDialog title="Delete conversation" message="Delete this conversation?" onConfirm={remove} onClose={() => setConfirmDel(false)} />
      )}
    </div>
  )
}

/** Provider and cost, the analysis facts used, the moment and the knowledge entries cited. */
function MessageMeta({ m, videoId, onKb }: { m: Message; videoId: number | null; onKb: (key: string) => void }) {
  const g = m.grounding || {}
  const bits: ReactNode[] = []
  if (m.provider && m.provider !== 'offline')
    bits.push(
      `${m.model || m.provider}${m.cost_usd != null ? ` · ${usd(m.cost_usd)} · ${m.tokens_in || 0}+${m.tokens_out || 0} tokens` : ''}`,
    )
  else bits.push('Offline coach')
  if (g.facts && g.facts.length) bits.push(`From your analysis: ${g.facts.map((f) => f.path).join(', ')}`)
  else if (g.bundle) bits.push('Given your analysis')
  if (g.moment && videoId != null)
    bits.push(
      <>
        Moment <Link to={studioUrl(videoId, g.moment.t_sec)}>{g.moment.t_sec}s in Studio</Link>
      </>,
    )
  if (g.kb && g.kb.length)
    bits.push(
      <>
        Knowledge:{' '}
        {g.kb.map((k, i) => (
          <span key={k}>
            {i > 0 && ', '}
            <button type="button" className="coach-link" onClick={() => onKb(k)}>
              {k}
            </button>
          </span>
        ))}
      </>,
    )
  return (
    <>
      {bits.map((b, i) => (
        <span key={i}>
          {i > 0 && ' · '}
          {b}
        </span>
      ))}
    </>
  )
}
