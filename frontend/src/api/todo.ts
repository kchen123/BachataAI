// Founders' shared to-do list (admin only). Stored as founders/todo.html in GCS.
import { api } from './client'

export type TodoItem = { id: string; text: string; done: boolean }
export type TodoList = { items: TodoItem[] }

export const todoKey = ['admin', 'todo'] as const

export const getTodo = () => api<TodoList>('/api/admin/todo')
export const addTodo = (text: string) => api<TodoList>('/api/admin/todo', { method: 'POST', json: { text } })
export const updateTodo = (id: string, data: { done?: boolean; text?: string }) =>
  api<TodoList>(`/api/admin/todo/${encodeURIComponent(id)}`, { method: 'PATCH', json: data })
export const deleteTodo = (id: string) =>
  api<TodoList>(`/api/admin/todo/${encodeURIComponent(id)}`, { method: 'DELETE' })

// The guidelines tab: one free-form HTML page (founders/guidelines.html).
export type Guidelines = { html: string }
export const guidelinesKey = ['admin', 'todo', 'guidelines'] as const
export const getGuidelines = () => api<Guidelines>('/api/admin/todo/guidelines')
export const saveGuidelines = (html: string) =>
  api<Guidelines>('/api/admin/todo/guidelines', { method: 'PUT', json: { html } })
