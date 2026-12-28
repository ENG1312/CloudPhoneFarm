import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../lib/api'
import type { Device, Group, User, Workflow } from '../lib/types'
import { canOperate, fmtDate, useLiveEvent } from '../lib/hooks'
import { Empty, errMsg, Loading, Modal, Notice, StatusBadge } from '../components/ui'

function GroupModal({ group, devices, onClose, onSaved }: { group: Group | null; devices: Device[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(group ? group.name : '')
  const [description, setDescription] = useState(group ? group.description : '')
  const [ids, setIds] = useState<string[]>(group ? group.device_ids : [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const toggle = (id: string) => setIds((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) { setError('Group name is required'); return }
    setBusy(true)
    setError('')
    try {
      if (group) await api.updateGroup(group.id, { name: name.trim(), description: description.trim(), device_ids: ids })
      else await api.createGroup({ name: name.trim(), description: description.trim(), device_ids: ids })
      onSaved()
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={group ? 'Edit group' : 'New device group'} onClose={onClose}>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <form onSubmit={submit}>
        <div className="field"><label>Group name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Group 01 · Devices 1–10" maxLength={80} required /></div>
        <div className="field"><label>Description</label><input className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional note about this group" maxLength={255} /></div>
        <div className="section-title">Devices ({ids.length} selected)</div>
        {devices.length === 0 ? <div className="small muted">No devices exist yet.</div> : (
          <div style={{ maxHeight: 260, overflow: 'auto', border: '1px solid var(--border)', borderRadius: 10, padding: 8 }}>
            {devices.map((d) => (
              <label key={d.id} className="row" style={{ padding: '5px 4px', justifyContent: 'flex-start', cursor: 'pointer' }}>
                <input type="checkbox" checked={ids.includes(d.id)} onChange={() => toggle(d.id)} />
                <span>{d.name}</span>
                <StatusBadge status={d.status} />
                <span className="small muted mono">{d.adb_serial}</span>
              </label>
            ))}
          </div>
        )}
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 14 }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Saving…' : group ? 'Save changes' : 'Create group'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function GroupsPage({ user }: { user: User }) {
  const canWrite = canOperate(user.role)
  const [groups, setGroups] = useState<Group[]>([])
  const [devices, setDevices] = useState<Device[]>([])
  const [workflows, setWorkflows] = useState<Workflow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [editing, setEditing] = useState<Group | null | 'new'>(null)
  const [busyGroup, setBusyGroup] = useState<number | null>(null)
  const [runWf, setRunWf] = useState<Record<number, string>>({})

  const load = useCallback(async () => {
    try {
      const [g, d, w] = await Promise.all([api.groups(), api.devices(), api.workflows()])
      setGroups(g); setDevices(d); setWorkflows(w); setError('')
    } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])
  useLiveEvent((evt) => { if (evt.type === 'device.created' || evt.type === 'device.deleted') load() })

  const groupAction = async (g: Group, action: string) => {
    if (action === 'delete' && !window.confirm('Delete group "' + g.name + '"? Devices are not deleted.')) return
    setBusyGroup(g.id)
    setNotice({ text: '', kind: '' })
    try {
      if (action === 'delete') {
        await api.deleteGroup(g.id)
        setNotice({ text: 'Group "' + g.name + '" deleted', kind: 'ok' })
      } else {
        const res = await api.groupAction(g.id, action)
        setNotice({ text: g.name + ': ' + res.message, kind: res.ok ? 'ok' : 'error' })
      }
      await load()
    } catch (e) {
      setNotice({ text: errMsg(e), kind: 'error' })
    } finally { setBusyGroup(null) }
  }

  const runWorkflow = async (g: Group) => {
    const wfId = runWf[g.id]
    if (!wfId) { setNotice({ text: 'Pick a workflow first', kind: 'error' }); return }
    setBusyGroup(g.id)
    try {
      const runs = await api.runWorkflow(Number(wfId), { group_id: g.id })
      setNotice({ text: 'Queued ' + runs.length + ' run(s) for ' + g.name + '. Follow them in Automations.', kind: 'ok' })
    } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) } finally { setBusyGroup(null) }
  }

  if (loading) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Groups</h1>
          <div className="sub">Bundle devices (e.g. Group 01 · Devices 1–10) and run start/stop/restart or a workflow on the whole group at once.</div>
        </div>
        {canWrite && <button className="btn primary" onClick={() => setEditing('new')}>+ New group</button>}
      </div>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      {groups.length === 0 ? <Empty text="No groups yet. Create one to control many devices with a single action." /> : (
        <div className="devices-grid">
          {groups.map((g) => {
            const members = g.device_ids.map((id) => devices.find((d) => d.id === id)).filter((d): d is Device => !!d)
            const running = members.filter((d) => d.status === 'running').length
            const busy = busyGroup === g.id
            return (
              <div key={g.id} className="card">
                <div className="row between">
                  <strong style={{ fontSize: 16 }}>{g.name}</strong>
                  <span className="badge badge-neutral">{g.device_count} device(s)</span>
                </div>
                {g.description && <div className="small muted" style={{ marginTop: 4 }}>{g.description}</div>}
                <div className="small muted" style={{ marginTop: 4 }}>{running} running · created {fmtDate(g.created_at)}</div>
                <div style={{ marginTop: 10 }}>
                  {members.length === 0 ? <span className="small muted">No devices assigned.</span> : members.map((d) => (
                    <span key={d.id} className="chip"><span className={'dot ' + d.status} />{d.name}</span>
                  ))}
                </div>
                {canWrite && (
                  <>
                    <div className="row" style={{ marginTop: 12 }}>
                      <button className="btn small" disabled={busy || members.length === 0} onClick={() => groupAction(g, 'start')}>Start all</button>
                      <button className="btn small" disabled={busy || members.length === 0} onClick={() => groupAction(g, 'stop')}>Stop all</button>
                      <button className="btn small" disabled={busy || members.length === 0} onClick={() => groupAction(g, 'restart')}>Restart all</button>
                    </div>
                    <div className="row" style={{ marginTop: 10 }}>
                      <select className="input" style={{ flex: 1 }} value={runWf[g.id] || ''} onChange={(e) => setRunWf((prev) => ({ ...prev, [g.id]: e.target.value }))}>
                        <option value="">Choose a workflow…</option>
                        {workflows.filter((w) => w.enabled).map((w) => <option key={w.id} value={String(w.id)}>{w.name}</option>)}
                      </select>
                      <button className="btn small primary" disabled={busy || !runWf[g.id]} onClick={() => runWorkflow(g)}>Run</button>
                    </div>
                    <div className="row between" style={{ marginTop: 12 }}>
                      <div className="row">
                        <button className="btn small ghost" onClick={() => setEditing(g)}>Edit</button>
                        <button className="btn small danger" disabled={busy} onClick={() => groupAction(g, 'delete')}>Delete</button>
                      </div>
                      {busy && <div className="spinner" />}
                    </div>
                  </>
                )}
              </div>
            )
          })}
        </div>
      )}

      {editing && (
        <GroupModal
          group={editing === 'new' ? null : editing}
          devices={devices}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); setNotice({ text: 'Group saved', kind: 'ok' }); load() }}
        />
      )}
    </div>
  )
}
