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
