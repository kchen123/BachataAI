// Coach: grounded coach reports, conversations with the coach, and the knowledge base it cites.
// ?video=<id> preselects a video and builds its report; ?video=<id>&t=<sec> starts a conversation
// about that moment instead. All tabs stay mounted, so a conversation survives switching tabs.
import { useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { Tabs } from '../../ui'
import { AskTab, type AskHandle } from './AskTab'
import { KnowledgeTab } from './KnowledgeTab'
import { ReportTab } from './ReportTab'
import './coach.css'

const TABS = [
  { key: 'report', label: 'Report' },
  { key: 'ask', label: 'Ask' },
  { key: 'kb', label: 'Knowledge' },
] as const
type Tab = (typeof TABS)[number]['key']

/** Same rule as the Flask page: a positive number of seconds, at most 6 hours. */
function parseT(v: string | null) {
  const n = v == null ? NaN : parseFloat(v)
  return Number.isFinite(n) && n > 0 ? Math.min(n, 6 * 3600) : null
}

export default function CoachPage() {
  const [params] = useSearchParams()
  const [preset] = useState(() => {
    const v = Number(params.get('video'))
    const video = Number.isInteger(v) && v > 0 ? String(v) : ''
    return { video, t: video ? parseT(params.get('t')) : null }
  })
  const [tab, setTab] = useState<Tab>(preset.t != null ? 'ask' : 'report')
  const [kbOpened, setKbOpened] = useState(false)
  const [kbKey, setKbKey] = useState<string | null>(null)
  const ask = useRef<AskHandle>(null)

  function go(t: Tab) {
    if (t === 'kb') setKbOpened(true)
    setTab(t)
  }
  function openKb(key: string) {
    setKbKey(key)
    go('kb')
  }
  function askAbout(videoId: number, question: string) {
    go('ask')
    void ask.current?.askAbout(videoId, question)
  }

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={tab} onChange={go} items={TABS.map((t) => ({ key: t.key, label: t.label }))} />
      </TopbarSlot>
      <div className="coach-panel" hidden={tab !== 'report'}>
        <ReportTab presetVideo={preset.video} autoRun={!!preset.video && preset.t == null} onKb={openKb} onAsk={askAbout} />
      </div>
      <div className="coach-panel" hidden={tab !== 'ask'}>
        <AskTab ref={ask} presetVideo={preset.video} presetT={preset.t} onKb={openKb} />
      </div>
      {kbOpened || tab === 'kb' ? (
        <div className="coach-panel" hidden={tab !== 'kb'}>
          <KnowledgeTab entryKey={kbKey} onOpen={setKbKey} />
        </div>
      ) : null}
    </>
  )
}
