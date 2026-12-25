// Repertoire: every move the user knows or is learning (library), spaced-repetition practice,
// the PASO move catalogue and tagging moves in videos. The tab lives in ?tab= and a video to
// tag can be preselected with ?video= (both as on the Flask page). Tabs stay mounted once
// opened, so switching away keeps their state (the chosen video, marked times).
import { useEffect, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { Tabs } from '../../ui'
import { BrowseTab } from './BrowseTab'
import { LibraryTab } from './LibraryTab'
import { PracticeTab } from './PracticeTab'
import { TagTab } from './TagTab'
import './repertoire.css'

const TABS = [
  { key: 'library', label: 'Library' },
  { key: 'practice', label: 'Practice today' },
  { key: 'browse', label: 'Browse moves' },
  { key: 'tag', label: 'Tag videos' },
] as const
type Tab = (typeof TABS)[number]['key']
const isTab = (v: string | null): v is Tab => TABS.some((t) => t.key === v)

export default function RepertoirePage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('tab')
  const tab: Tab = isTab(q) ? q : 'library'
  const videoParam = params.get('video')
  const [opened, setOpened] = useState<Set<Tab>>(() => new Set([tab]))
  if (!opened.has(tab)) setOpened(new Set(opened).add(tab))

  useEffect(() => {
    document.title = 'My Repertoire · Paso'
  }, [])

  const select = (t: Tab) => {
    const next = new URLSearchParams(params)
    if (t === 'library') next.delete('tab')
    else next.set('tab', t)
    setParams(next, { replace: true })
  }

  const panel = (key: Tab, node: ReactNode) =>
    opened.has(key) && (
      <div key={key} className="rep-panel" hidden={tab !== key}>
        {node}
      </div>
    )

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={tab} onChange={select} items={TABS.map((t) => ({ key: t.key, label: t.label }))} />
      </TopbarSlot>
      {panel('library', <LibraryTab />)}
      {panel('practice', <PracticeTab active={tab === 'practice'} />)}
      {panel('browse', <BrowseTab />)}
      {panel('tag', <TagTab initialVideo={videoParam} />)}
    </>
  )
}
