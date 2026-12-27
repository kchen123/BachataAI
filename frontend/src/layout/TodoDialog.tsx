// Founders' shared to-do list: add, tick off, delete. Admin only.
// Saved as one HTML file in GCS (founders/todo.html), so it can also be edited there without a deploy.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import { addTodo, deleteTodo, getTodo, todoKey, updateTodo, type TodoList } from '../api/todo'
import { Button, Empty, Modal, Spinner, toast } from '../ui'

export function TodoDialog({ onClose }: { onClose: () => void }) {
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
      toast({ tone: 'error', title: 'Could not save', detail: e instanceof Error ? e.message : String(e) })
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
  const open = items.filter((i) => !i.done).length

  return (
    <Modal
      title={`To-do${items.length ? ` · ${open} open` : ''}`}
      size="lg"
      closeOnBackdrop
      onClose={onClose}
      actions={
        <Button
          variant="ghost"
          size="sm"
          icon={<RefreshCw />}
          label="Refresh"
          disabled={list.isFetching}
          onClick={() => list.refetch()}
        />
      }
    >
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
    </Modal>
  )
}
