// Control: the admin console. One tab per area; the selected tab lives in ?tab= so reloads keep it.
// Tabs stay mounted once opened (hidden when not selected), so switching away keeps their state,
// e.g. a running anime conversion or a loaded 3D clip.
import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { Tabs } from '../../ui'
import { AdminTab } from './AdminTab'
import { AigcTab } from './AigcTab'
import { AnalysisTab } from './AnalysisTab'
import { ConfigTab } from './ConfigTab'
import { LabTab } from './LabTab'
import { Mannequin3DTab } from './Mannequin3DTab'
import { PitchTab } from './PitchTab'
import './control.css'

const TABS = [
  { key: 'admin', label: 'Admin' },
  { key: 'config', label: 'Config' },
  { key: 'analysis', label: 'Analysis' },
  { key: 'aigc', label: 'AIGC' },
  { key: 'pitch', label: 'Pitch' },
  { key: '3d', label: '3D' },
  { key: 'lab', label: 'Lab' },
] as const
type Tab = (typeof TABS)[number]['key']
const isTab = (v: string | null): v is Tab => TABS.some((t) => t.key === v)

export default function ControlPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('tab')
  const tab: Tab = isTab(q) ? q : 'admin'
  const [opened, setOpened] = useState<Set<Tab>>(() => new Set([tab]))
  if (!opened.has(tab)) setOpened(new Set(opened).add(tab))

  const panel = (key: Tab, node: ReactNode) =>
    opened.has(key) && (
      <div key={key} className="ctl-panel" hidden={tab !== key}>
        {node}
      </div>
    )

  return (
    <>
      <TopbarSlot>
        <Tabs
          flush
          value={tab}
          onChange={(t) => setParams(t === 'admin' ? {} : { tab: t })}
          items={TABS.map((t) => ({ key: t.key, label: t.label }))}
        />
      </TopbarSlot>
      {panel('admin', <AdminTab />)}
      {panel('config', <ConfigTab />)}
      {panel('analysis', <AnalysisTab />)}
      {panel('aigc', <AigcTab />)}
      {panel('pitch', <PitchTab active={tab === 'pitch'} />)}
      {panel('3d', <Mannequin3DTab active={tab === '3d'} />)}
      {panel('lab', <LabTab />)}
    </>
  )
}
