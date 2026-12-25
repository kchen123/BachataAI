import { useQuery } from '@tanstack/react-query'
import { api } from './client'

export type User = {
  id: number
  username: string
  display_name: string | null
  email: string | null
  role: 'admin' | 'user'
  created_at: string | null
}

export type Session = { logged_in: boolean; user: User | null; is_admin: boolean; tier: string | null }

export const sessionKey = ['auth', 'me'] as const

export function useSession() {
  return useQuery({ queryKey: sessionKey, queryFn: () => api<Session>('/api/auth/me') })
}

export const login = (username: string, password: string) =>
  api<Session>('/api/auth/login', { method: 'POST', json: { username, password } })

export const logout = () => api<Session>('/api/auth/logout', { method: 'POST' })

export const updateAccount = (data: { username?: string; display_name?: string; email?: string }) =>
  api<Session>('/api/account', { method: 'PATCH', json: data })
