// Founders' pop-up (admin only), two tabs:
//   Tasks      — shared to-do list: add, tick off, delete (GCS: founders/todo.html)
//   Guidelines — one free-form HTML page (GCS: founders/guidelines.html)
// Both are plain HTML files in the bucket, so they can be edited there without a deploy.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import {
  addTodo, deleteTodo, getGuidelines, getTodo, guidelinesKey, saveGuidelines, todoKey, updateTodo, type TodoList,
} from '../api/todo'
import { Button, Empty, Modal, Spinner, Tabs, toast } from '../ui'

type Tab = 'tasks' | 'guidelines'

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function TodoDialog({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('tasks')
  const list = useQuery({ queryKey: todoKey, queryFn: getTodo })
  const guide = useQuery({ queryKey: guidelinesKey, queryFn: getGuidelines })
  const [editing, setEditing] = useState(false)
  const current = tab === 'tasks' ? list : guide
  const open = (list.data?.items ?? []).filter((i) => !i.done).length

  return (
    <Modal
      title="Founders"
      size="lg"
      closeOnBackdrop={!editing}
      onClose={onClose}
      actions={
        <Button
          variant="ghost"
          size="sm"
          icon={<RefreshCw />}
          label="Refresh"
          disabled={current.isFetching || editing}
          onClick={() => current.refetch()}
        />
      }
    >
      <Tabs<Tab>
        items={[
          { key: 'tasks', label: 'Tasks', count: list.data ? open : undefined },
          { key: 'guidelines', label: 'Guidelines' },
        ]}
        value={tab}
        onChange={(t) => !editing && setTab(t)}
      />
      <div className="todo__panel">
        {tab === 'tasks' ? <TasksTab /> : <GuidelinesTab editing={editing} setEditing={setEditing} />}
      </div>
    </Modal>
  )
}

function TasksTab() {
  const queryClient = useQueryClient()
  const list = useQuery({ queryKey: todoKey, queryFn: getTodo })
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(action: () => Promise<TodoList>) {
    setBusy(true)
    try {
      queryClient.setQueryData(todoKey, await action())
      return true
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save', detail: errText(e) })
      return false
    } finally {
      setBusy(false)
    }
  }

  async function add() {
    if (!text.trim()) return
    if (await run(() => addTodo(text.trim()))) setText('')
  }

  const items = list.data?.items ?? []

  return (
    <>
      <form
        className="todo__add"
        onSubmit={(e) => {
          e.preventDefault()
          add()
        }}
      >
        <input
          className="input"
          placeholder="Add a task for you and Haseeb…"
          value={text}
          maxLength={500}
          autoFocus
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" icon={<Plus />} disabled={busy || !text.trim()}>Add</Button>
      </form>

      {list.isLoading ? (
        <Spinner />
      ) : list.isError ? (
        <Empty>Could not load the list.</Empty>
      ) : items.length === 0 ? (
        <Empty>Nothing to do yet.</Empty>
      ) : (
        <ul className="todo__list">
          {items.map((item) => (
            <li key={item.id} className={`todo__item${item.done ? ' todo__item--done' : ''}`}>
              <label>
                <input
                  type="checkbox"
                  checked={item.done}
                  disabled={busy}
                  onChange={(e) => run(() => updateTodo(item.id, { done: e.target.checked }))}
                />
                <span>{item.text}</span>
              </label>
              <Button
                variant="ghost"
                size="sm"
                icon={<X />}
                label="Delete"
                disabled={busy}
                onClick={() => run(() => deleteTodo(item.id))}
              />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function GuidelinesTab({ editing, setEditing }: { editing: boolean; setEditing: (v: boolean) => void }) {
  const queryClient = useQueryClient()
  const guide = useQuery({ queryKey: guidelinesKey, queryFn: getGuidelines })
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    try {
      queryClient.setQueryData(guidelinesKey, await saveGuidelines(draft))
      setEditing(false)
      toast({ tone: 'success', title: 'Guidelines saved' })
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save', detail: errText(e) })
    } finally {
      setBusy(false)
    }
  }

  if (guide.isLoading) return <Spinner />
  if (guide.isError || !guide.data) return <Empty>Could not load the guidelines.</Empty>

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
          <span className="todo__hint">HTML · saved to founders/guidelines.html</span>
          <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          <Button variant="primary" disabled={busy || !draft.trim()} onClick={save}>Save</Button>
        </div>
      </div>
    )
  }

  return (
    <div className="todo__guide">
      {/* sandbox: the page is shown, never run (no scripts, no access to the app) */}
      <iframe className="todo__frame" title="Guidelines" sandbox="" srcDoc={guide.data.html} />
      <div className="todo__guide-bar">
        <span className="todo__hint">Edit here, or edit founders/guidelines.html in the bucket (no deploy needed).</span>
        <Button
          icon={<Pencil />}
          onClick={() => {
            setDraft(guide.data.html)
            setEditing(true)
          }}
        >
          Edit
        </Button>
      </div>
    </div>
  )
}
