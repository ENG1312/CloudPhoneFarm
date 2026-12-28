import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import type { DashboardSummary, Device, Host, User } from '../lib/types'
import { canOperate, shortId, useLiveEvent } from '../lib/hooks'
import DeviceThumb from '../components/DeviceThumb'
import { Empty, errMsg, Loading, Modal, Notice, StatusBadge } from '../components/ui'

const AVD_IMAGES: Record<string, string> = {
  '15': 'system-images;android-35;google_apis;x86_64',
  '14': 'system-images;android-34;google_apis;x86_64',
  '13': 'system-images;android-33;google_apis;x86_64',
  '12': 'system-images;android-31;google_apis;x86_64',
}
const STATUS_FILTERS = ['all', 'running', 'starting', 'stopped', 'offline', 'error']

function Stat({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="card stat">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

function CreateDeviceModal({ hosts, onClose, onCreated }: { hosts: Host[]; onClose: () => void; onCreated: (d: Device) => void }) {
  const [name, setName] = useState('')
  const [hostId, setHostId] = useState('')
  const [engine, setEngine] = useState('avd')
  const [avdVersion, setAvdVersion] = useState('14')
  const [redroidVersion, setRedroidVersion] = useState('11')
  const [serial, setSerial] = useState('')
  const [cpuCores, setCpuCores] = useState('')
  const [memoryMb, setMemoryMb] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) { setError('Please enter a device name'); return }
    const config: Record<string, unknown> = {}
    let androidVersion = ''
    if (engine === 'avd') {
      if (!AVD_IMAGES[avdVersion]) { setError('Unsupported Android version'); return }
      config.system_image = AVD_IMAGES[avdVersion]
      androidVersion = avdVersion
    } else if (engine === 'redroid') {
      config.image = 'redroid/redroid:' + redroidVersion + '.0.0-latest'
      androidVersion = redroidVersion
    } else {
      if (!serial.trim()) { setError('Enter the ADB serial of an existing device, e.g. 192.168.1.50:5555'); return }
      config.serial = serial.trim()
    }
    setBusy(true)
    setError('')
    try {
      const d = await api.createDevice({
        name: name.trim(), host_id: hostId === '' ? null : Number(hostId), engine,
        android_version: androidVersion || null, config,
        cpu_cores: cpuCores ? Number(cpuCores) : null, memory_mb: memoryMb ? Number(memoryMb) : null,
      })
      onCreated(d)
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="New virtual device" onClose={onClose}>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <form onSubmit={submit}>
        <div className="field">
          <label>Device name</label>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. QA Phone 01" maxLength={64} required />
        </div>
        <div className="field">
          <label>Host</label>
          <select className="input" value={hostId} onChange={(e) => setHostId(e.target.value)}>
            <option value="">Local runtime (this control-plane server)</option>
            {hosts.map((h) => <option key={h.id} value={String(h.id)}>{h.name} ({h.status})</option>)}
          </select>
          <span className="hint">Remote hosts must run the CloudPhoneFarm agent and be registered under Hosts.</span>
        </div>
        <div className="grid-2">
          <div className="field">
            <label>Runtime engine</label>
            <select className="input" value={engine} onChange={(e) => setEngine(e.target.value)}>
              <option value="avd">Android Emulator (AVD)</option>
              <option value="redroid">Redroid container</option>
              <option value="external">External ADB device (observe only)</option>
            </select>
          </div>
          {engine === 'avd' && (
            <div className="field">
              <label>Android version (AVD system image)</label>
              <select className="input" value={avdVersion} onChange={(e) => setAvdVersion(e.target.value)}>
                <option value="15">Android 15</option><option value="14">Android 14</option>
                <option value="13">Android 13</option><option value="12">Android 12</option>
              </select>
            </div>
          )}
          {engine === 'redroid' && (
            <div className="field">
              <label>Android version (Redroid image)</label>
              <select className="input" value={redroidVersion} onChange={(e) => setRedroidVersion(e.target.value)}>
                <option value="14">Android 14</option><option value="13">Android 13</option>
                <option value="12">Android 12</option><option value="11">Android 11</option>
              </select>
            </div>
          )}
        </div>
        {engine === 'external' && (
          <div className="field">
            <label>ADB serial</label>
            <input className="input" value={serial} onChange={(e) => setSerial(e.target.value)} placeholder="192.168.1.50:5555 or emulator-5554" />
            <span className="hint">The device must already be reachable by ADB on the selected host. External devices are observed and controlled, never started or stopped.</span>
          </div>
        )}
        <div className="grid-2">
          <div className="field">
            <label>vCPU (optional)</label>
            <input className="input" type="number" min={1} max={64} value={cpuCores} onChange={(e) => setCpuCores(e.target.value)} placeholder="host default" />
          </div>
          <div className="field">
            <label>RAM in MB (optional)</label>
            <input className="input" type="number" min={256} max={65536} value={memoryMb} onChange={(e) => setMemoryMb(e.target.value)} placeholder="host default" />
          </div>
        </div>
        <p className="small muted">Creating a device provisions a real AVD or Redroid definition on the host. It starts in "stopped" state; press Start to boot it. The dashboard only shows "running" after ADB and Android confirm the boot.</p>
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Provisioning…' : 'Create device'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function DashboardPage({ user }: { user: User }) {
  const navigate = useNavigate()
  const canWrite = canOperate(user.role)
  const [devices, setDevices] = useState<Device[]>([])
  const [hosts, setHosts] = useState<Host[]>([])
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [selected, setSelected] = useState<string[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [bulkBusy, setBulkBusy] = useState(false)
  const [showCreate, setShowCreate] = useState(false)

  const load = useCallback(async () => {
    try {
      const [d, s, h] = await Promise.all([api.devices(), api.dashboard(), api.hosts()])
      setDevices(d)
      setSummary(s)
      setHosts(h)
      setError('')
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])
  useEffect(() => { const t = window.setInterval(load, 10000); return () => window.clearInterval(t) }, [load])
  useLiveEvent((evt) => {
    if (evt.type === 'device.updated' || evt.type === 'device.created' || evt.type === 'device.deleted' || evt.type === 'host.updated' || evt.type === 'run.updated') load()
  })

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return devices.filter((d) => {
      if (statusFilter !== 'all' && d.status !== statusFilter) return false
      if (!q) return true
      return d.name.toLowerCase().includes(q) || d.adb_serial.toLowerCase().includes(q) || d.id.toLowerCase().includes(q)
    })
  }, [devices, search, statusFilter])

  const toggleSelect = (id: string) => {
    setSelected((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])
  }
  const allVisibleSelected = filtered.length > 0 && filtered.every((d) => selected.includes(d.id))
  const toggleAll = () => {
    if (allVisibleSelected) setSelected((prev) => prev.filter((id) => !filtered.some((d) => d.id === id)))
    else setSelected((prev) => Array.from(new Set([...prev, ...filtered.map((d) => d.id)])))
  }

  const act = async (device: Device, action: string) => {
    if (action === 'delete' && !window.confirm('Delete "' + device.name + '"? This stops the instance and deletes its AVD/Redroid definition.')) return
    setBusyId(device.id)
    setNotice({ text: '', kind: '' })
    try {
      const res = await api.deviceAction(device.id, action)
      setNotice({ text: device.name + ': ' + (res.message || action + ' requested'), kind: 'ok' })
      await load()
    } catch (e) {
      setNotice({ text: device.name + ': ' + errMsg(e), kind: 'error' })
      await load()
    } finally {
      setBusyId(null)
    }
  }

  const bulk = async (action: string) => {
    if (selected.length === 0) return
    if (action === 'delete' && !window.confirm('Delete ' + selected.length + ' selected device(s)? This cannot be undone.')) return
    setBulkBusy(true)
    setNotice({ text: '', kind: '' })
    try {
      const res = await api.bulkAction(selected, action)
      const failed = (res.results || []).filter((r) => !r.ok)
      setNotice({
        text: res.message + (failed.length ? ' — ' + failed.map((f) => (f.name || f.device_id) + ': ' + f.message).join('; ') : ''),
        kind: res.ok ? 'ok' : 'error',
      })
      setSelected(failed.map((f) => f.device_id))
      await load()
    } catch (e) {
      setNotice({ text: errMsg(e), kind: 'error' })
      await load()
    } finally {
      setBulkBusy(false)
    }
  }

  if (loading && devices.length === 0) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Devices</h1>
          <div className="sub">Every device below is a real AVD or Redroid instance observed through ADB. Status changes only after the host confirms it.</div>
        </div>
        {canWrite && <button className="btn primary" onClick={() => setShowCreate(true)}>+ New device</button>}
      </div>

      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      {summary && (
        <div className="stats-grid">
          <Stat label="Total devices" value={summary.total_devices} sub={summary.total_hosts + ' host(s), ' + summary.hosts_online + ' online'} />
          <Stat label="Running" value={summary.running} />
          <Stat label="Stopped" value={summary.stopped} />
          <Stat label="Starting / stopping" value={summary.starting} />
          <Stat label="Offline" value={summary.offline} />
          <Stat label="Errors" value={summary.error} />
          <Stat label="Running tasks" value={summary.running_tasks} sub={summary.passed_tasks_today + ' passed today'} />
          <Stat label="Failed tasks today" value={summary.failed_tasks_today} />
          <Stat label="Avg CPU" value={summary.avg_cpu_percent === null ? '—' : summary.avg_cpu_percent + '%'} sub="running devices" />
          <Stat label="Avg RAM" value={summary.avg_mem_percent === null ? '—' : summary.avg_mem_percent + '%'} sub="running devices" />
        </div>
      )}

      <div className="toolbar">
        <input className="input" placeholder="Search by name, serial or ID" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select className="input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          {STATUS_FILTERS.map((s) => <option key={s} value={s}>{s === 'all' ? 'All statuses' : s}</option>)}
        </select>
        {filtered.length > 0 && (
          <label className="row small muted" style={{ gap: 6 }}>
            <input type="checkbox" checked={allVisibleSelected} onChange={toggleAll} /> Select all visible ({filtered.length})
          </label>
        )}
      </div>

      {selected.length > 0 && (
        <div className="card" style={{ marginBottom: 14, padding: 12 }}>
          <div className="row between">
            <strong>{selected.length} selected</strong>
            <div className="row">
              {canWrite && (
                <>
                  <button className="btn small" disabled={bulkBusy} onClick={() => bulk('start')}>Start</button>
                  <button className="btn small" disabled={bulkBusy} onClick={() => bulk('stop')}>Stop</button>
                  <button className="btn small" disabled={bulkBusy} onClick={() => bulk('restart')}>Restart</button>
                  <button className="btn small danger" disabled={bulkBusy} onClick={() => bulk('delete')}>Delete</button>
                </>
              )}
              <button className="btn small ghost" onClick={() => setSelected([])}>Clear selection</button>
            </div>
          </div>
        </div>
      )}

      {filtered.length === 0 ? (
        <Empty text={devices.length === 0 ? 'No devices yet. Use "+ New device" to provision your first virtual Android device on a host.' : 'No devices match the current filters.'} />
      ) : (
        <div className="devices-grid">
          {filtered.map((d) => {
            const isBusy = busyId === d.id
            return (
              <div key={d.id} className="card device-card" onClick={() => navigate('/devices/' + d.id)}>
                {canWrite && (
                  <input className="check" type="checkbox" checked={selected.includes(d.id)}
                    onClick={(e) => e.stopPropagation()} onChange={() => toggleSelect(d.id)} aria-label={'Select ' + d.name} />
                )}
                <DeviceThumb device={d} />
                <div className="name">
                  <span>{d.name}</span>
                  <StatusBadge status={d.status} />
                </div>
                <div className="small muted mono" style={{ marginTop: 4 }}>{d.adb_serial}</div>
                <div className="small muted" style={{ marginTop: 2 }}>
                  Android {d.android_version} · {d.engine.toUpperCase()} · {d.host_name || 'local'} · #{shortId(d.id)}
                </div>
                {d.status_detail && <div className="small" style={{ marginTop: 6, color: d.status === 'error' ? '#fca5a5' : 'var(--muted)' }}>{d.status_detail}</div>}
                {canWrite && (
                  <div className="row" style={{ marginTop: 10 }} onClick={(e) => e.stopPropagation()}>
                    {['stopped', 'offline', 'error', 'stopping'].includes(d.status) && (
                      <button className="btn small primary" disabled={isBusy} onClick={() => act(d, 'start')}>Start</button>
                    )}
                    {['running', 'starting'].includes(d.status) && d.engine !== 'external' && (
                      <>
                        <button className="btn small" disabled={isBusy} onClick={() => act(d, 'stop')}>Stop</button>
                        <button className="btn small" disabled={isBusy} onClick={() => act(d, 'restart')}>Restart</button>
                      </>
                    )}
                    <button className="btn small danger" disabled={isBusy} onClick={() => act(d, 'delete')}>Delete</button>
                    {isBusy && <div className="spinner" />}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {showCreate && (
        <CreateDeviceModal
          hosts={hosts}
          onClose={() => setShowCreate(false)}
          onCreated={(d) => { setShowCreate(false); setNotice({ text: 'Device "' + d.name + '" created (status: ' + d.status + '). Press Start to boot it.', kind: 'ok' }); load() }}
        />
      )}
    </div>
  )
}
