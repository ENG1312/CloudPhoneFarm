import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import type { AuditEntry, User } from '../lib/types'
import { fmtDate } from '../lib/hooks'
import { Empty, errMsg, Loading, Notice } from '../components/ui'

export default function AuditPage({ user }: { user: User }) {
  const isAdmin = user.role === 'admin'
  const [entries, setEntries] = useState<AuditEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('')

  const load = useCallback(async () => {
    try { setEntries(await api.audit(300)); setError('') } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])
  useEffect(() => { if (isAdmin) load() }, [isAdmin, load])

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return entries
    return entries.filter((e) => e.action.toLowerCase().includes(q) || e.user_email.toLowerCase().includes(q) || e.target_id.toLowerCase().includes(q))
  }, [entries, filter])

  if (!isAdmin) return <Notice text="Only administrators can read the audit log." kind="error" />
  if (loading) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Audit log</h1>
          <div className="sub">Every login, device action, control command, automation and admin change is recorded with the acting user and IP.</div>
        </div>
        <button className="btn small" onClick={load}>Refresh</button>
      </div>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <div className="toolbar"><input className="input" placeholder="Filter by action, user or target id" value={filter} onChange={(e) => setFilter(e.target.value)} /></div>
      {filtered.length === 0 ? <Empty text="No audit entries match." /> : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th><th>Detail</th><th>IP</th></tr></thead>
            <tbody>
              {filtered.map((e) => (
                <tr key={e.id}>
                  <td className="small" style={{ whiteSpace: 'nowrap' }}>{fmtDate(e.ts)}</td>
                  <td className="small">{e.user_email}</td>
                  <td><span className="badge badge-neutral">{e.action}</span></td>
                  <td className="small mono">{e.target_type}{e.target_id ? ':' + e.target_id.slice(0, 12) : ''}</td>
                  <td className="small mono" style={{ maxWidth: 360, wordBreak: 'break-word' }}>{JSON.stringify(e.detail)}</td>
                  <td className="small mono">{e.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
