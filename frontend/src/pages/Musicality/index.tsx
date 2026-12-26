// Musicality: analyse songs (beat, 1-8 count, breaks, sections, dancer timing), a rhythm trainer and
// musicality concepts. Tabs stay mounted once opened, so a playing song or the trainer keeps going
// when switching tabs. ?video=<id> opens (or preselects) that video's song.
import { useState, type ReactNode } from 'react'
import { TopbarSlot } from '../../layout/AppShell'
import { Tabs } from '../../ui'
import { LearnTab } from './LearnTab'
import { SongsTab } from './SongsTab'
import { TrainerTab } from './TrainerTab'
import './musicality.css'

const TABS = [
  { key: 'songs', label: 'Songs' },
  { key: 'trainer', label: 'Rhythm trainer' },
  { key: 'learn', label: 'Basics' },
] as const
type Tab = (typeof TABS)[number]['key']

export default function MusicalityPage() {
  const [tab, setTab] = useState<Tab>('songs')
  const [opened, setOpened] = useState<Set<Tab>>(() => new Set<Tab>(['songs']))
  if (!opened.has(tab)) setOpened(new Set(opened).add(tab))

  const panel = (key: Tab, node: ReactNode) =>
    opened.has(key) && (
      <div key={key} className="mus-panel" hidden={tab !== key}>
        {node}
      </div>
    )

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={tab} onChange={setTab} items={TABS.map((t) => ({ key: t.key, label: t.label }))} />
      </TopbarSlot>
      {panel('songs', <SongsTab />)}
      {panel('trainer', <TrainerTab />)}
      {panel('learn', <LearnTab />)}
    </>
  )
}
