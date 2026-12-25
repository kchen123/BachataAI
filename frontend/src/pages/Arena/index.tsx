// Arena: Jack & Jill practice (drawn song, role, spotlight challenge and time limit; a judge-style
// practice estimate from the linked video), competition prep plans and how scoring works.
// The tab lives in ?tab=. Tabs stay mounted once opened, so a running round clock keeps going
// when switching to another tab (as on the Flask page).
import { useEffect, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TopbarSlot } from '../../layout/AppShell'
import { ConfirmDialog, Tabs } from '../../ui'
import { AboutTab } from './AboutTab'
import { deleteSession, drawRound, errorMessage, useRefresh, type Selection } from './api'
import { CompetitionTab } from './CompetitionTab'
import { PracticeTab } from './PracticeTab'
import './arena.css'

const TABS = [
  { key: 'practice', label: 'Jack & Jill practice' },
  { key: 'comp', label: 'Competition prep' },
  { key: 'about', label: 'How scoring works' },
] as const
type Tab = (typeof TABS)[number]['key']
const isTab = (v: string | null): v is Tab => TABS.some((t) => t.key === v)

export default function ArenaPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('tab')
  const tab: Tab = isTab(q) ? q : 'practice'
  const [opened, setOpened] = useState<Set<Tab>>(() => new Set([tab]))
  if (!opened.has(tab)) setOpened(new Set(opened).add(tab))
  const select = (t: Tab) => setParams(t === 'practice' ? {} : { tab: t }, { replace: true })

  const refresh = useRefresh()
  const [current, setCurrent] = useState<Selection>(null)
  const [planId, setPlanId] = useState<number | null>(null)
  const [deleting, setDeleting] = useState<number | null>(null)
  const [drawError, setDrawError] = useState('')

  useEffect(() => {
    document.title = 'Arena · Paso'
  }, [])

  const open = (sessionId: number, runId: number | null = null) => {
    setDrawError('')
    setCurrent({ sessionId, runId })
  }

  async function draw(sessionId: number) {
    setDrawError('')
    try {
      const r = await drawRound(sessionId)
      await refresh()
      setCurrent({ sessionId, runId: r.id })
    } catch (e) {
      setDrawError(errorMessage(e))
    }
  }

  /** "Mock J&J round" from a competition plan: open that session in practice and draw a round. */
  async function mock(sessionId: number) {
    select('practice')
    open(sessionId)
    await draw(sessionId)
  }

  const panel = (key: Tab, node: ReactNode) =>
    opened.has(key) && (
      <div key={key} className="arena-panel" hidden={tab !== key}>
        {node}
      </div>
    )

  return (
    <>
      <TopbarSlot>
        <Tabs flush value={tab} onChange={select} items={TABS.map((t) => ({ key: t.key, label: t.label }))} />
      </TopbarSlot>
      {panel(
        'practice',
        <PracticeTab
          current={current}
          onOpen={open}
          onDraw={draw}
          drawError={drawError}
          onDelete={setDeleting}
        />,
      )}
      {panel('comp', <CompetitionTab planId={planId} onOpenPlan={setPlanId} onDelete={setDeleting} onMock={mock} />)}
      {panel('about', <AboutTab />)}
      {deleting !== null && (
        <ConfirmDialog
          title="Delete session"
          message="Delete this session and all its rounds?"
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            await deleteSession(deleting)
            if (current?.sessionId === deleting) setCurrent(null)
            if (planId === deleting) setPlanId(null)
            await refresh()
          }}
        />
      )}
    </>
  )
}
