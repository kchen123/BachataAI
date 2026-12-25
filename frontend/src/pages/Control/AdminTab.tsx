// Admin tab: headline stats, the users table and the tiers table, each row opening an edit dialog.
import { AlertTriangle, Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Badge, Button, ConfirmDialog, EmptyState, Modal, SearchInput, Spinner, Stat, toast, Toolbar } from '../../ui'
import {
  createTier,
  createUser,
  deleteTier,
  deleteUser,
  errorMessage,
  fmtDate,
  updateTier,
  updateUser,
  useOverview,
  useRefreshOverview,
  type AdminUser,
  type Tier,
} from './api'

const matches = (q: string, values: unknown[]) => !q || values.some((v) => String(v ?? '').toLowerCase().includes(q))
const money = (v: number | string | null) => (v === null || v === '' || Number(v) === 0 ? '—' : String(v))

export function AdminTab() {
  const overview = useOverview()
  const [userQ, setUserQ] = useState('')
  const [tierQ, setTierQ] = useState('')
  // undefined: closed; null: new; otherwise the row being edited
  const [editUser, setEditUser] = useState<AdminUser | null | undefined>(undefined)
  const [editTier, setEditTier] = useState<Tier | null | undefined>(undefined)

  if (overview.isPending) return <Spinner />
  if (overview.isError)
    return <EmptyState tone="error" icon={<AlertTriangle />} title="Could not load the overview" text={errorMessage(overview.error)} />

  const { stats, users, tiers } = overview.data
  const uq = userQ.trim().toLowerCase()
  const tq = tierQ.trim().toLowerCase()
  const shownUsers = users.filter((u) =>
    matches(uq, [u.id, u.username, u.display_name, u.email, u.role, u.tier_name ?? 'none', u.video_count, u.analysis_count, fmtDate(u.created_at)]),
  )
  const shownTiers = tiers.filter((t) => matches(tq, [t.id, t.name, t.month_rev, t.year_rev]))

  return (
    <div className="ctl-stack">
      <div className="ctl-stats">
        <Stat label="Users" value={stats.users} />
        <Stat label="Videos" value={stats.videos} />
        <Stat label="Analyses done" value={stats.analyses_done} />
        <Stat label="Running" value={stats.analyses_running} />
        <Stat label="Errors" value={stats.analyses_error} />
      </div>

      <section>
        <h3 className="ctl-section-title">Users</h3>
        <Toolbar>
          <SearchInput value={userQ} onChange={setUserQ} placeholder="Search users" />
          <Button variant="primary" icon={<Plus />} onClick={() => setEditUser(null)}>
            New user
          </Button>
        </Toolbar>
        <div className="table-wrap">
          <table className="table table--clickable">
            <thead>
              <tr>
                <th className="num">ID</th>
                <th>Username</th>
                <th>Display name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Tier</th>
                <th className="num">Videos</th>
                <th className="num">Analyses</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {shownUsers.map((u) => (
                <tr key={u.id} onClick={() => setEditUser(u)}>
                  <td className="num ctl-mono">{u.id}</td>
                  <td>{u.username}</td>
                  <td>{u.display_name || '—'}</td>
                  <td>{u.email || '—'}</td>
                  <td>{u.role === 'admin' ? <Badge tone="accent">admin</Badge> : 'user'}</td>
                  <td>
                    <Badge>{u.tier_name || 'none'}</Badge>
                  </td>
                  <td className="num">{u.video_count}</td>
                  <td className="num">{u.analysis_count}</td>
                  <td className="ctl-muted">{fmtDate(u.created_at)}</td>
                </tr>
              ))}
              {shownUsers.length === 0 && (
                <tr>
                  <td colSpan={9} className="ctl-empty-row">
                    No users
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h3 className="ctl-section-title">Tiers</h3>
        <Toolbar>
          <SearchInput value={tierQ} onChange={setTierQ} placeholder="Search tiers" />
          <Button variant="primary" icon={<Plus />} onClick={() => setEditTier(null)}>
            New tier
          </Button>
        </Toolbar>
        <div className="table-wrap">
          <table className="table table--clickable">
            <thead>
              <tr>
                <th className="num">ID</th>
                <th>Name</th>
                <th className="num">Monthly rev</th>
                <th className="num">Annual rev</th>
              </tr>
            </thead>
            <tbody>
              {shownTiers.map((t) => (
                <tr key={t.id} onClick={() => setEditTier(t)}>
                  <td className="num ctl-mono">{t.id}</td>
                  <td>{t.name}</td>
                  <td className="num">{money(t.month_rev)}</td>
                  <td className="num">{money(t.year_rev)}</td>
                </tr>
              ))}
              {shownTiers.length === 0 && (
                <tr>
                  <td colSpan={4} className="ctl-empty-row">
                    No tiers
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {editUser !== undefined && <UserDialog user={editUser} tiers={tiers} onClose={() => setEditUser(undefined)} />}
      {editTier !== undefined && <TierDialog tier={editTier} onClose={() => setEditTier(undefined)} />}
    </div>
  )
}

// ── User dialog ──────────────────────────────────────────────────────────────

function UserDialog({ user, tiers, onClose }: { user: AdminUser | null; tiers: Tier[]; onClose: () => void }) {
  const refresh = useRefreshOverview()
  const [username, setUsername] = useState(user?.username ?? '')
  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [email, setEmail] = useState(user?.email ?? '')
  const [role, setRole] = useState<'admin' | 'user'>(user?.role ?? 'user')
  const [tierId, setTierId] = useState(user?.tier_id ? String(user.tier_id) : '')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  async function save(e?: FormEvent) {
    e?.preventDefault()
    const body = {
      username: username.trim(),
      display_name: displayName.trim(),
      email: email.trim(),
      role,
      tier_id: tierId ? Number(tierId) : null,
      ...(password.trim() ? { password: password.trim() } : {}),
    }
    if (!body.username) return setError('Username is required')
    if (!user && !body.password) return setError('Password is required for new users')
    setBusy(true)
    setError(null)
    try {
      if (user) await updateUser(user.id, body)
      else await createUser(body)
      await refresh()
      toast(user ? `Saved ${body.username}` : `Created ${body.username}`)
      onClose()
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  return (
    <>
      <Modal
        title={user ? `Edit user #${user.id}` : 'New user'}
        onClose={onClose}
        footer={
          <>
            {user && (
              <Button variant="danger" className="ctl-foot-left" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            )}
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => save()} disabled={busy}>
              {busy ? 'Saving…' : 'Save'}
            </Button>
          </>
        }
      >
        <form className="form-stack" onSubmit={save}>
          <label className="field">
            Username
            <input className="input" autoFocus autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} />
          </label>
          <label className="field">
            Display name
            <input className="input" autoComplete="off" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </label>
          <label className="field">
            Email
            <input className="input" type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <div className="ctl-form-row">
            <label className="field">
              Role
              <select className="input" value={role} onChange={(e) => setRole(e.target.value as 'admin' | 'user')}>
                <option value="user">user</option>
                <option value="admin">admin</option>
              </select>
            </label>
            <label className="field">
              Tier
              <select className="input" value={tierId} onChange={(e) => setTierId(e.target.value)}>
                <option value="">none</option>
                {tiers.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="field">
            {user ? 'New password' : 'Password'}
            <input className="input" type="text" autoComplete="off" spellCheck={false} value={password} onChange={(e) => setPassword(e.target.value)} />
            {user && <span className="form-hint">Leave empty to keep the current password.</span>}
          </label>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" hidden />
        </form>
      </Modal>
      {confirmDelete && user && (
        <ConfirmDialog
          title="Delete user"
          message={`This will permanently delete ${user.username} and cannot be undone.`}
          onClose={() => setConfirmDelete(false)}
          onConfirm={async () => {
            await deleteUser(user.id)
            await refresh()
            toast(`Deleted ${user.username}`)
            onClose()
          }}
        />
      )}
    </>
  )
}

// ── Tier dialog ──────────────────────────────────────────────────────────────

const numText = (v: number | string | null | undefined) => (v === null || v === undefined || Number(v) === 0 ? '' : String(v))

function TierDialog({ tier, onClose }: { tier: Tier | null; onClose: () => void }) {
  const refresh = useRefreshOverview()
  const [name, setName] = useState(tier?.name ?? '')
  const [monthRev, setMonthRev] = useState(numText(tier?.month_rev))
  const [yearRev, setYearRev] = useState(numText(tier?.year_rev))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  async function save(e?: FormEvent) {
    e?.preventDefault()
    const body = { name: name.trim(), month_rev: parseFloat(monthRev) || 0, year_rev: parseFloat(yearRev) || 0 }
    if (!body.name) return setError('Name is required')
    setBusy(true)
    setError(null)
    try {
      if (tier) await updateTier(tier.id, body)
      else await createTier(body)
      await refresh()
      toast(tier ? `Saved ${body.name}` : `Created ${body.name}`)
      onClose()
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  return (
    <>
      <Modal
        size="sm"
        title={tier ? `Edit tier #${tier.id}` : 'New tier'}
        onClose={onClose}
        footer={
          <>
            {tier && (
              <Button variant="danger" className="ctl-foot-left" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            )}
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => save()} disabled={busy}>
              {busy ? 'Saving…' : 'Save'}
            </Button>
          </>
        }
      >
        <form className="form-stack" onSubmit={save}>
          <label className="field">
            Name
            <input className="input" autoFocus autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <div className="ctl-form-row">
            <label className="field">
              Monthly revenue
              <input className="input" type="number" step="0.01" min="0" value={monthRev} onChange={(e) => setMonthRev(e.target.value)} />
            </label>
            <label className="field">
              Annual revenue
              <input className="input" type="number" step="0.01" min="0" value={yearRev} onChange={(e) => setYearRev(e.target.value)} />
            </label>
          </div>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" hidden />
        </form>
      </Modal>
      {confirmDelete && tier && (
        <ConfirmDialog
          title="Delete tier"
          message={`This will permanently delete ${tier.name}. Users assigned to it will lose their tier.`}
          onClose={() => setConfirmDelete(false)}
          onConfirm={async () => {
            await deleteTier(tier.id)
            await refresh()
            toast(`Deleted ${tier.name}`)
            onClose()
          }}
        />
      )}
    </>
  )
}
