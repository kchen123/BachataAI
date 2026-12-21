// The signed-in user's profile: view, edit (username, display name, email), sign out.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { logout, sessionKey, updateAccount, useSession } from '../api/auth'
import { Badge, Button, Modal, toast } from '../ui'

const fmtDate = (s: string | null | undefined) =>
  s ? new Date(s.replace(' ', 'T')).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '—'

export function AccountDialog({ onClose }: { onClose: () => void }) {
  const { data } = useSession()
  const user = data?.user
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState({ username: '', display_name: '', email: '' })

  if (!user) return null

  function startEdit() {
    setForm({ username: user!.username, display_name: user!.display_name ?? '', email: user!.email ?? '' })
    setEditing(true)
  }

  async function save() {
    setBusy(true)
    try {
      queryClient.setQueryData(sessionKey, await updateAccount(form))
      setEditing(false)
      toast({ tone: 'success', title: 'Account updated' })
    } catch (e) {
      toast({ tone: 'error', title: 'Could not save', detail: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    queryClient.setQueryData(sessionKey, await logout())
    navigate('/login')
  }

  const field = (key: keyof typeof form, label: string) => (
    <label className="field">
      {label}
      <input className="input" value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </label>
  )

  return (
    <Modal
      title="Account"
      size="sm"
      closeOnBackdrop={!editing}
      onClose={onClose}
      footer={
        editing ? (
          <>
            <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
            <Button variant="primary" disabled={busy || !form.username.trim()} onClick={save}>Save</Button>
          </>
        ) : (
          <>
            <Button variant="danger" onClick={signOut}>Sign out</Button>
            <Button variant="primary" onClick={startEdit}>Edit</Button>
          </>
        )
      }
    >
      {editing ? (
        <div className="stack">
          {field('username', 'Username')}
          {field('display_name', 'Display name')}
          {field('email', 'Email')}
        </div>
      ) : (
        <dl className="kv">
          <dt>Username</dt>
          <dd>{user.username}</dd>
          <dt>Display name</dt>
          <dd>{user.display_name || '—'}</dd>
          <dt>Email</dt>
          <dd>{user.email || '—'}</dd>
          <dt>Role</dt>
          <dd><Badge tone={user.role === 'admin' ? 'accent' : undefined}>{user.role}</Badge></dd>
          <dt>Plan</dt>
          <dd>{data?.tier ?? '—'}</dd>
          <dt>Joined</dt>
          <dd>{fmtDate(user.created_at)}</dd>
        </dl>
      )}
    </Modal>
  )
}
