// Tasks pop-up (admin only). Two tabs in the header, Tasks | Guidelines. Each tab is a whole HTML
// page kept in GCS (founders/tasks.html, founders/guidelines.html) and shown as-is, like the
// Leumeah Design tabs: change the content by editing or re-uploading the file, no deploy.
//
// The page runs in a sandboxed frame (scripts on, but no access to the app, its cookies or the
// API). To save itself (e.g. after a tick box is ticked) it posts
//   { type: 'paso:save', html: '<!DOCTYPE html>…' }
// to the parent, which writes that HTML back to the same file.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { getPage, pageKey, savePage, type PageName } from '../api/todo'
import { Button, Empty, Modal, Spinner, Tabs, toast } from '../ui'

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function TodoDialog({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<PageName>('tasks')
  const [editing, setEditing] = useState(false)
  const page = useQuery({ queryKey: pageKey(tab), queryFn: () => getPage(tab) })

  return (
    <Modal
      title={
        <Tabs<PageName>
          flush
          items={[
            { key: 'tasks', label: 'Tasks' },
            { key: 'guidelines', label: 'Guidelines' },
          ]}
          value={tab}
          onChange={(t) => !editing && setTab(t)}
        />
      }
      size="lg"
      closeOnBackdrop={!editing}
      onClose={onClose}
      actions={
        <Button
          variant="ghost"
          size="sm"
          icon={<RefreshCw />}
          label="Refresh"
          disabled={page.isFetching || editing}
          onClick={() => page.refetch()}
        />
      }
    >
      <div className="todo__panel">
        <HtmlPage key={tab} name={tab} editing={editing} setEditing={setEditing} />
      </div>
    </Modal>
  )
}

function HtmlPage({ name, editing, setEditing }: { name: PageName; editing: boolean; setEditing: (v: boolean) => void }) {
  const queryClient = useQueryClient()
  const page = useQuery({ queryKey: pageKey(name), queryFn: () => getPage(name) })
  const frame = useRef<HTMLIFrameElement>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)

  // Saves requested by the page itself (tick boxes). The frame already shows the new state,
  // so the cached copy is not replaced (that would reload the frame); Refresh re-reads the file.
  useEffect(() => {
    async function onMessage(e: MessageEvent) {
      if (e.source !== frame.current?.contentWindow) return
      const msg = e.data as { type?: string; html?: unknown }
      if (msg?.type !== 'paso:save' || typeof msg.html !== 'string') return
      try {
        await savePage(name, msg.html)
      } catch (err) {
        toast({ tone: 'error', title: 'Could not save', detail: errText(err) })
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [name])

  async function saveDraft() {
    setBusy(true)
    try {
      queryClient.setQueryData(pageKey(name), await savePage(name, draft))
      setEditing(false)
      toast({ tone: 'success', title: 'Saved' })
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save', detail: errText(e) })
    } finally {
      setBusy(false)
    }
  }

  if (page.isLoading) return <Spinner />
  if (page.isError || !page.data) return <Empty>Could not load this page.</Empty>

  if (editing) {
    return (
      <div className="todo__guide">
        <textarea
          className="input todo__source"
          value={draft}
          spellCheck={false}
          autoFocus
          onChange={(e) => setDraft(e.target.value)}
        />
        <div className="todo__guide-bar">
          <span className="todo__hint">HTML · saved to founders/{name}.html</span>
          <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          <Button variant="primary" disabled={busy || !draft.trim()} onClick={saveDraft}>Save</Button>
        </div>
      </div>
    )
  }

  return (
    <div className="todo__guide">
      {/* allow-scripts without allow-same-origin: the page runs, but can't reach the app or the API */}
      <iframe ref={frame} className="todo__frame" title={name} sandbox="allow-scripts" srcDoc={page.data.html} />
      <div className="todo__guide-bar">
        <span className="todo__hint">founders/{name}.html in GCS: edit here or upload a new file (no deploy needed).</span>
        <Button
          icon={<Pencil />}
          onClick={() => {
            setDraft(page.data.html)
            setEditing(true)
          }}
        >
          Edit
        </Button>
      </div>
    </div>
  )
}
