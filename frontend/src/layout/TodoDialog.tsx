// Tasks pop-up (admin only), two tabs in the header:
//   Tasks      — shared task table: For, Title, Description; tick off, delete (GCS: founders/todo.html)
//   Guidelines — one free-form HTML page (GCS: founders/guidelines.html)
// Both are plain HTML files in the bucket, so they can be edited there without a deploy.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import {
  addTodo, deleteTodo, getGuidelines, getTodo, guidelinesKey, PEOPLE, saveGuidelines, todoKey, updateTodo, type TodoList,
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
      title={
        <Tabs<Tab>
          flush
          items={[
            { key: 'tasks', label: 'Tasks', count: list.data ? open : undefined },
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
          disabled={current.isFetching || editing}
          onClick={() => current.refetch()}
        />
      }
    >
      <div className="todo__panel">
        {tab === 'tasks' ? <TasksTab /> : <GuidelinesTab editing={editing} setEditing={setEditing} />}
      </div>
    </Modal>
  )
}

function TasksTab() {
  const queryClient = useQueryClient()
  const list = useQuery({ queryKey: todoKey, queryFn: getTodo })
  const [form, setForm] = useState({ for: 'KC', title: '', description: '' })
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
    if (!form.title.trim()) return
    const task = { for: form.for, title: form.title.trim(), description: form.description.trim() }
    if (await run(() => addTodo(task))) setForm({ ...form, title: '', description: '' })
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
        <select
          className="input todo__for"
          aria-label="For"
          value={form.for}
          onChange={(e) => setForm({ ...form, for: e.target.value })}
        >
          {PEOPLE.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        <input
          className="input todo__title-input"
          placeholder="Title"
          aria-label="Title"
          value={form.title}
          maxLength={500}
          autoFocus
          onChange={(e) => setForm({ ...form, title: e.target.value })}
        />
        <textarea
          className="input todo__desc-input"
          placeholder="Description (optional) — one point per line"
          aria-label="Description"
          rows={3}
          value={form.description}
          maxLength={4000}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <Button type="submit" variant="primary" icon={<Plus />} disabled={busy || !form.title.trim()}>Add</Button>
      </form>

      {list.isLoading ? (
        <Spinner />
      ) : list.isError ? (
        <Empty>Could not load the tasks.</Empty>
      ) : items.length === 0 ? (
        <Empty>No tasks yet.</Empty>
      ) : (
        <div className="table-wrap">
          <table className="table todo__table">
            <thead>
              <tr>
                <th className="todo__col-done">Done</th>
                <th className="todo__col-for">For</th>
                <th className="todo__col-title">Title</th>
                <th>Description</th>
                <th className="todo__col-del" aria-label="Delete" />
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id} className={item.done ? 'todo__row--done' : undefined}>
                  <td className="todo__col-done">
                    <input
                      type="checkbox"
                      aria-label={item.done ? `Mark "${item.title}" not done` : `Mark "${item.title}" done`}
                      checked={item.done}
                      disabled={busy}
                      onChange={(e) => run(() => updateTodo(item.id, { done: e.target.checked }))}
                    />
                  </td>
                  <td className="todo__col-for">{item.for || '—'}</td>
                  <td className="todo__col-title">{item.title}</td>
                  <td className="todo__desc">{item.description}</td>
                  <td className="todo__col-del">
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={<X />}
                      label="Delete"
                      disabled={busy}
                      onClick={() => run(() => deleteTodo(item.id))}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
