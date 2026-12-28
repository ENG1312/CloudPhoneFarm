import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../lib/api'
import type { User } from '../lib/types'
import { fmtDate } from '../lib/hooks'
import { errMsg, Loading, Modal, Notice } from '../components/ui'

export default function UsersPage({ user }: { user: User }) {
  const isAdmin = user.role === 'admin'
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [showAdd, setShowAdd] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('operator')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try { setUsers(await api.users()); setError('') } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])
  useEffect(() => { if (isAdmin) load() }, [isAdmin, load])

  const createUser = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.createUser({ email: email.trim(), password, role })
      setShowAdd(false); setEmail(''); setPassword(''); setRole('operator')
      setNotice({ text: 'User created', kind: 'ok' })
      await load()
    } catch (err) { setError(errMsg(err)) } finally { setBusy(false) }
  }

  const changeRole = async (u: User, newRole: string) => {
    try { await api.updateUser(u.id, { role: newRole }); await load() } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }
  const toggleActive = async (u: User) => {
    try { await api.updateUser(u.id, { is_active: !u.is_active }); await load() } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }
  const remove = async (u: User) => {
    if (!window.confirm('Delete user ' + u.email + '?')) return
    try { await api.deleteUser(u.id); await load() } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  if (!isAdmin) return <Notice text="Only administrators can manage users." kind="error" />
  if (loading) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Team</h1>
          <div className="sub">Role-based access: admins manage hosts/users, operators control devices and run automations, viewers have read-only access.</div>
        </div>
        <button className="btn primary" onClick={() => setShowAdd(true)}>+ Add user</button>
      </div>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Created</th><th /></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}>
                <td>{u.email}{u.id === user.id && <span className="small muted"> (you)</span>}</td>
                <td>
                  <select className="input" style={{ width: 130 }} value={u.role} onChange={(e) => changeRole(u, e.target.value)}>
                    <option value="admin">admin</option><option value="operator">operator</option><option value="viewer">viewer</option>
                  </select>
                </td>
                <td><span className={'badge ' + (u.is_active ? 'badge-running' : 'badge-stopped')}>{u.is_active ? 'active' : 'disabled'}</span></td>
                <td className="small">{fmtDate(u.created_at)}</td>
                <td>
                  <div className="row" style={{ gap: 6 }}>
                    <button className="btn small ghost" onClick={() => toggleActive(u)} disabled={u.id === user.id}>{u.is_active ? 'Disable' : 'Enable'}</button>
                    <button className="btn small danger" onClick={() => remove(u)} disabled={u.id === user.id}>Delete</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showAdd && (
        <Modal title="Add team member" onClose={() => setShowAdd(false)}>
          <form onSubmit={createUser}>
            <div className="field"><label>Email</label><input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
            <div className="field"><label>Initial password (min 8 characters)</label><input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required autoComplete="new-password" /></div>
            <div className="field"><label>Role</label>
              <select className="input" value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="operator">operator — control devices, groups, automations</option>
                <option value="viewer">viewer — read-only</option>
                <option value="admin">admin — everything, incl. hosts and users</option>
              </select>
            </div>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="btn ghost" onClick={() => setShowAdd(false)}>Cancel</button>
              <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Creating…' : 'Create user'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
