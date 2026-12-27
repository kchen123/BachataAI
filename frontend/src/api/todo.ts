// Shared task table (admin only). Stored as founders/todo.html in GCS.
import { api } from './client'

export type TodoItem = { id: string; for: string; title: string; description: string; done: boolean }
export type TodoFields = { title: string; description?: string; for?: string }
export const PEOPLE = ['KC', 'Haseeb'] as const
export type TodoList = { items: TodoItem[] }

export const todoKey = ['admin', 'todo'] as const

export const getTodo = () => api<TodoList>('/api/admin/todo')
export const addTodo = (task: TodoFields) => api<TodoList>('/api/admin/todo', { method: 'POST', json: task })
export const updateTodo = (id: string, data: Partial<TodoFields> & { done?: boolean }) =>
  api<TodoList>(`/api/admin/todo/${encodeURIComponent(id)}`, { method: 'PATCH', json: data })
export const deleteTodo = (id: string) =>
  api<TodoList>(`/api/admin/todo/${encodeURIComponent(id)}`, { method: 'DELETE' })

// The guidelines tab: one free-form HTML page (founders/guidelines.html).
export type Guidelines = { html: string }
export const guidelinesKey = ['admin', 'todo', 'guidelines'] as const
export const getGuidelines = () => api<Guidelines>('/api/admin/todo/guidelines')
export const saveGuidelines = (html: string) =>
  api<Guidelines>('/api/admin/todo/guidelines', { method: 'PUT', json: { html } })

// Pop-up tabs shown as whole HTML pages from GCS (founders/<name>.html): edit the file, no deploy.
export type PageName = 'tasks' | 'guidelines'
export const pageKey = (name: PageName) => ['admin', 'todo', 'page', name] as const
export const getPage = (name: PageName) => api<Guidelines>(`/api/admin/todo/pages/${name}`)
export const savePage = (name: PageName, html: string) =>
  api<Guidelines>(`/api/admin/todo/pages/${name}`, { method: 'PUT', json: { html } })
