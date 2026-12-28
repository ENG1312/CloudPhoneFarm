import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../lib/api'
import type { Host, User } from '../lib/types'
import { fmtDate, useLiveEvent } from '../lib/hooks'
import { Empty, errMsg, Loading, Modal, Notice, StatusBadge } from '../components/ui'

interface DiscoveredDevice { serial: string; state: string; details: Record<string, string>; managed: boolean }

function AddHostModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [token, setToken] = useState('')
  const [appiumUrl, setAppiumUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.createHost({ name: name.trim(), base_url: baseUrl.trim(), token: token.trim(), appium_url: appiumUrl.trim() || null })
      onSaved()
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Register emulator host" onClose={onClose}>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <form onSubmit={submit}>
        <div className="field"><label>Host name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="emu-host-01" required maxLength={80} /></div>
        <div className="field"><label>Agent base URL (reachable from the control plane)</label><input className="input mono" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://10.0.0.20:9100" required /></div>
        <div className="field"><label>Agent token</label><input className="input mono" type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="same value as AGENT_TOKEN on the host" required minLength={8} /></div>
        <div className="field"><label>Appium server URL (optional)</label><input className="input mono" value={appiumUrl} onChange={(e) => setAppiumUrl(e.target.value)} placeholder="http://10.0.0.20:4723" /></div>
        <p className="small muted">The agent runs on a Linux machine with the Android SDK (AVD) and optionally Docker (Redroid). It must be reachable from this backend over a private network or VPN; protect it with the shared token and TLS at the proxy.</p>
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Checking host…' : 'Register host'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function HostsPage({ user }: { user: User }) {
  const isAdmin = user.role === 'admin'
  const [hosts, setHosts] = useState<Host[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [showAdd, setShowAdd] = useState(false)
  const [checking, setChecking] = useState<number | null>(null)
  const [discover, setDiscover] = useState<{ host: Host; devices: DiscoveredDevice[] } | null>(null)
  const [discoverBusy, setDiscoverBusy] = useState('')

  const load = useCallback(async () => {
    try { setHosts(await api.hosts()); setError('') } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])

  useEffect(() => { if (isAdmin) load() }, [isAdmin, load])
  useLiveEvent((evt) => { if (isAdmin && evt.type === 'host.updated') load() })

  const check = async (h: Host) => {
    setChecking(h.id)
    setNotice({ text: '', kind: '' })
    try {
      const res = await api.checkHost(h.id)
      setNotice({ text: res.ok ? h.name + ' is online (' + JSON.stringify(res.info) + ')' : h.name + ' did not respond: ' + JSON.stringify(res.info), kind: res.ok ? 'ok' : 'error' })
      await load()
    } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) } finally { setChecking(null) }
  }

  const remove = async (h: Host) => {
    if (!window.confirm('Remove host "' + h.name + '"? Devices on it must be deleted first.')) return
    try { await api.deleteHost(h.id); setNotice({ text: 'Host removed', kind: 'ok' }); await load() }
    catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  const openDiscover = async (h: Host) => {
    try {
      const res = await api.discoverHost(h.id)
      setDiscover({ host: h, devices: res.devices })
    } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  const importExternal = async (serial: string) => {
    if (!discover) return
    const name = window.prompt('Name for this external device', 'External ' + serial)
    if (!name) return
    setDiscoverBusy(serial)
    try {
      await api.createDevice({ name, host_id: discover.host.id, engine: 'external', config: { serial } })
      setNotice({ text: 'Added "' + name + '" as an observed external device. It is read-only for power actions.', kind: 'ok' })
      const res = await api.discoverHost(discover.host.id)
      setDiscover({ host: discover.host, devices: res.devices })
      await load()
    } catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) } finally { setDiscoverBusy('') }
  }

  if (!isAdmin) return <Notice text="Only administrators can manage hosts." kind="error" />
  if (loading) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Hosts</h1>
          <div className="sub">Emulator compute hosts running the CloudPhoneFarm agent. Devices belong to exactly one host; add more hosts to scale horizontally.</div>
        </div>
        <button className="btn primary" onClick={() => setShowAdd(true)}>+ Register host</button>
      </div>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      {hosts.length === 0 ? <Empty text="No remote hosts registered yet. The backend can also run AVDs locally when LOCAL_RUNTIME_ENABLED=true." /> : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Host</th><th>Status</th><th>Endpoint</th><th>Capabilities</th><th>Devices</th><th>Last seen</th><th /></tr></thead>
            <tbody>
              {hosts.map((h) => {
                const info = h.info || {}
                return (
                  <tr key={h.id}>
                    <td><strong>{h.name}</strong><div className="small muted mono">#{h.id}</div></td>
                    <td><StatusBadge status={h.status} /></td>
                    <td className="mono small">{h.base_url}<div className="muted">{h.appium_url ? 'Appium: ' + h.appium_url : 'Appium: not set'}</div></td>
                    <td>
                      <div>
                        <span className="chip">ADB {info.adb_available ? '✓' : '✗'}</span>
                        <span className="chip">AVD {info.emulator_available ? '✓' : '✗'}</span>
                        <span className="chip">Docker {info.docker_available ? '✓' : '✗'}</span>
                      </div>
                      {typeof info.cpu_count === 'number' && <div className="small muted">{String(info.cpu_count)} CPU core(s){typeof info.hostname === 'string' ? ' · ' + info.hostname : ''}</div>}
                    </td>
                    <td>{h.device_count}</td>
                    <td className="small">{fmtDate(h.last_seen)}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        <button className="btn small" disabled={checking === h.id} onClick={() => check(h)}>{checking === h.id ? 'Checking…' : 'Check'}</button>
                        <button className="btn small ghost" onClick={() => openDiscover(h)}>Discover</button>
                        <button className="btn small danger" onClick={() => remove(h)}>Remove</button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {showAdd && <AddHostModal onClose={() => setShowAdd(false)} onSaved={() => { setShowAdd(false); setNotice({ text: 'Host registered', kind: 'ok' }); load() }} />}

      {discover && (
        <Modal title={'ADB devices on ' + discover.host.name} onClose={() => setDiscover(null)}>
          {discover.devices.length === 0 ? <div className="small muted">ADB reports no devices on this host.</div> : (
            <table className="table">
              <thead><tr><th>Serial</th><th>ADB state</th><th>Model</th><th /></tr></thead>
              <tbody>
                {discover.devices.map((d) => (
                  <tr key={d.serial}>
                    <td className="mono">{d.serial}</td>
                    <td><StatusBadge status={d.state === 'device' ? 'running' : 'error'} /> <span className="small muted">{d.state}</span></td>
                    <td className="small">{d.details.model || '—'}</td>
                    <td>{d.managed ? <span className="small muted">already managed</span> : (
                      <button className="btn small" disabled={discoverBusy === d.serial} onClick={() => importExternal(d.serial)}>{discoverBusy === d.serial ? 'Adding…' : 'Add as external'}</button>
                    )}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="small muted">Devices you started outside CloudPhoneFarm (for example emulators you booted manually) can be attached here as external, observed devices.</p>
        </Modal>
      )}
    </div>
  )
}
