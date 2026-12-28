import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import type { Device, DeviceMetric, Run, User } from '../lib/types'
import { canOperate, fmtDate, fmtDuration, useLiveEvent } from '../lib/hooks'
import DeviceStream from '../components/DeviceStream'
import { Empty, errMsg, Loading, Notice, StatusBadge } from '../components/ui'

function pct(used: number | null | undefined, total: number | null | undefined): number | null {
  if (used === null || used === undefined || !total) return null
  return Math.max(0, Math.min(100, (used / total) * 100))
}

function Meter({ label, value, valueText }: { label: string; value: number | null; valueText: string }) {
  return (
    <div className="meter">
      <div className="row between"><span className="small muted">{label}</span><span className="small">{valueText}</span></div>
      <div className="bar"><span style={{ width: (value === null ? 0 : value) + '%' }} /></div>
    </div>
  )
}

export default function DeviceDetailPage({ user }: { user: User }) {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const canWrite = canOperate(user.role)
  const [device, setDevice] = useState<Device | null>(null)
  const [metric, setMetric] = useState<DeviceMetric | null>(null)
  const [runs, setRuns] = useState<Run[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [busy, setBusy] = useState('')
  const [text, setText] = useState('')
  const [appPackage, setAppPackage] = useState('')
  const [shellCmd, setShellCmd] = useState('')
  const [shellOut, setShellOut] = useState('')
  const [logRunId, setLogRunId] = useState<string | null>(null)
  const [logText, setLogText] = useState('')
  const [logLoading, setLogLoading] = useState(false)

  const load = useCallback(async () => {
    if (!id) return
    try {
      const [d, m, r] = await Promise.all([api.device(id), api.latestMetric(id), api.deviceRuns(id)])
      setDevice(d)
      setMetric(m)
      setRuns(r)
      setError('')
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => { load() }, [load])
  useEffect(() => { const t = window.setInterval(load, 8000); return () => window.clearInterval(t) }, [load])

  useLiveEvent((evt) => {
    if (!id) return
    if (evt.type === 'device.updated' && evt.data && evt.data.id === id) setDevice(evt.data as Device)
    if (evt.type === 'device.deleted' && evt.data && evt.data.id === id) navigate('/')
    if (evt.type === 'device.metrics' && evt.data && evt.data.device_id === id) setMetric(evt.data as DeviceMetric)
    if (evt.type === 'run.updated' && evt.data && evt.data.device_id === id) api.deviceRuns(id).then(setRuns).catch(() => undefined)
  })

  const act = async (action: string) => {
    if (!id || !device) return
    if (action === 'delete' && !window.confirm('Delete "' + device.name + '"? This stops the instance and deletes its runtime definition.')) return
    setBusy(action)
    setNotice({ text: '', kind: '' })
    try {
      const res = await api.deviceAction(id, action)
      setNotice({ text: res.message || action + ' requested', kind: 'ok' })
      if (action === 'delete') { navigate('/'); return }
      await load()
    } catch (e) {
      setNotice({ text: errMsg(e), kind: 'error' })
      await load()
    } finally {
      setBusy('')
    }
  }

  const control = async (type: string, params: Record<string, unknown>, okText?: string) => {
    if (!id) return
    try {
      const res = await api.control(id, type, params)
      if (okText) setNotice({ text: okText, kind: 'ok' })
      else if (res.output) setNotice({ text: res.output, kind: 'ok' })
    } catch (e) {
      setNotice({ text: errMsg(e), kind: 'error' })
    }
  }

  const sendText = async (e: FormEvent) => {
    e.preventDefault()
    if (!text) return
    await control('text', { text }, 'Text sent to the device')
    setText('')
  }

  const openApp = async (e: FormEvent) => {
    e.preventDefault()
    const pkg = appPackage.trim()
    if (!pkg) return
    await control('open_app', { package: pkg }, 'Opened ' + pkg)
  }

  const runShell = async (e: FormEvent) => {
    e.preventDefault()
    if (!id || !shellCmd.trim()) return
    setShellOut('')
    try {
      const res = await api.shell(id, shellCmd.trim())
      setShellOut(res.output || '(no output)')
    } catch (err) {
      setShellOut('ERROR: ' + errMsg(err))
    }
  }

  const viewLog = async (runId: string) => {
    if (logRunId === runId) { setLogRunId(null); return }
    setLogRunId(runId)
    setLogLoading(true)
    setLogText('')
    try {
      const r = await api.run(runId)
      setLogText(r.log || '(empty log)')
    } catch (e) {
      setLogText('Could not load log: ' + errMsg(e))
    } finally {
      setLogLoading(false)
    }
  }

  if (loading && !device) return <Loading />
  if (!device) {
    return (
      <div>
        <Notice text={error || 'Device not found'} kind="error" />
        <Link className="btn" to="/">Back to devices</Link>
      </div>
    )
  }

  const interactive = canWrite && device.status === 'running'
  const ramPct = metric ? pct(metric.mem_used_mb, metric.mem_total_mb) : null
  const storagePct = metric ? pct(metric.storage_used_mb, metric.storage_total_mb) : null

  return (
    <div>
      <div className="page-head">
        <div>
          <Link to="/" className="small muted">← All devices</Link>
          <h1 style={{ marginTop: 4 }}>{device.name} <StatusBadge status={device.status} /></h1>
          <div className="sub mono">{device.adb_serial}{device.status_detail ? ' · ' + device.status_detail : ''}</div>
        </div>
        {canWrite && (
          <div className="row">
            {['stopped', 'offline', 'error', 'stopping'].includes(device.status) && (
              <button className="btn primary" disabled={!!busy} onClick={() => act('start')}>{busy === 'start' ? 'Starting…' : 'Start'}</button>
            )}
            {['running', 'starting'].includes(device.status) && device.engine !== 'external' && (
              <>
                <button className="btn" disabled={!!busy} onClick={() => act('stop')}>{busy === 'stop' ? 'Stopping…' : 'Stop'}</button>
                <button className="btn" disabled={!!busy} onClick={() => act('restart')}>{busy === 'restart' ? 'Restarting…' : 'Restart'}</button>
              </>
            )}
            <button className="btn danger" disabled={!!busy} onClick={() => act('delete')}>Delete</button>
          </div>
        )}
      </div>

      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      <div className="detail-grid">
        <div>
          <div className="card">
            <DeviceStream
              device={device}
              interactive={interactive}
              onTap={(x, y) => { control('tap', { x, y }) }}
              onSwipe={(x1, y1, x2, y2) => { control('swipe', { x1, y1, x2, y2, duration_ms: 300 }) }}
            />
            <div className="small muted" style={{ marginTop: 8 }}>
              {interactive ? 'Click the screen to tap, drag to swipe. The stream refreshes as PNG frames over WebSocket.' : (canWrite ? 'Start the device to enable the live screen and controls.' : 'Viewer role: the screen is read-only.')}
            </div>
          </div>

          <div className="card">
            <h3>Automation history</h3>
            {runs.length === 0 ? <Empty text="No automation runs for this device yet." /> : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr><th>Workflow</th><th>Status</th><th>Trigger</th><th>Started</th><th>Duration</th><th /></tr>
                  </thead>
                  <tbody>
                    {runs.map((r) => (
                      <tr key={r.id}>
                        <td>{r.workflow_name}</td>
                        <td><StatusBadge status={r.status} /></td>
                        <td>{r.trigger}</td>
                        <td className="small">{fmtDate(r.started_at || r.created_at)}</td>
                        <td className="small">{fmtDuration(r.started_at, r.finished_at)}</td>
                        <td><button className="btn small ghost" onClick={() => viewLog(r.id)}>{logRunId === r.id ? 'Hide log' : 'Log'}</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {logRunId && (
              <pre className="log">{logLoading ? 'Loading log…' : logText}</pre>
            )}
          </div>
        </div>

        <div>
          <div className="card">
            <h3>Metrics</h3>
            {metric ? (
              <>
                <Meter label="CPU" value={metric.cpu_percent} valueText={metric.cpu_percent === null ? '—' : metric.cpu_percent + '%'} />
                <Meter label="RAM" value={ramPct} valueText={metric.mem_used_mb !== null && metric.mem_total_mb !== null ? Math.round(metric.mem_used_mb) + ' / ' + Math.round(metric.mem_total_mb) + ' MB' : '—'} />
                <Meter label="Storage (/data)" value={storagePct} valueText={metric.storage_used_mb !== null && metric.storage_total_mb !== null ? Math.round(metric.storage_used_mb) + ' / ' + Math.round(metric.storage_total_mb) + ' MB' : '—'} />
                <Meter label="Battery" value={metric.battery_level} valueText={metric.battery_level === null ? '—' : metric.battery_level + '%'} />
                <div className="small muted">Sampled {fmtDate(metric.ts)} over ADB</div>
              </>
            ) : <div className="small muted">No metrics yet. They are collected every few seconds while the device is running.</div>}
          </div>

          <div className="card">
            <h3>Remote control</h3>
            {!canWrite && <div className="small muted" style={{ marginBottom: 8 }}>Your role ({user.role}) can view but not control devices.</div>}
            <form onSubmit={sendText} className="row" style={{ marginBottom: 10 }}>
              <input className="input" style={{ flex: 1 }} placeholder="Text to type on the device" value={text} onChange={(e) => setText(e.target.value)} disabled={!interactive} />
              <button className="btn" type="submit" disabled={!interactive || !text}>Send text</button>
            </form>
            <div className="keypad" style={{ marginBottom: 12 }}>
              <button className="btn small" disabled={!interactive} onClick={() => control('key_back', {}, 'BACK sent')}>Back</button>
              <button className="btn small" disabled={!interactive} onClick={() => control('key_home', {}, 'HOME sent')}>Home</button>
              <button className="btn small" disabled={!interactive} onClick={() => control('key_recents', {}, 'RECENTS sent')}>Recents</button>
              <button className="btn small" disabled={!interactive} onClick={() => control('key_enter', {}, 'ENTER sent')}>Enter</button>
            </div>
            <form onSubmit={openApp} style={{ marginBottom: 8 }}>
              <div className="field" style={{ marginBottom: 8 }}>
                <label>Open app (package)</label>
                <div className="row">
                  <input className="input" style={{ flex: 1 }} placeholder="com.android.settings" value={appPackage} onChange={(e) => setAppPackage(e.target.value)} disabled={!interactive} />
                  <button className="btn" type="submit" disabled={!interactive || !appPackage.trim()}>Open</button>
                  <button className="btn ghost" type="button" disabled={!interactive || !appPackage.trim()} onClick={() => control('close_app', { package: appPackage.trim() }, 'Closed ' + appPackage.trim())}>Force stop</button>
                </div>
              </div>
            </form>
            <form onSubmit={runShell}>
              <div className="field" style={{ marginBottom: 8 }}>
                <label>ADB shell command (allow-listed prefixes only)</label>
                <div className="row">
                  <input className="input mono" style={{ flex: 1 }} placeholder="getprop ro.build.version.release" value={shellCmd} onChange={(e) => setShellCmd(e.target.value)} disabled={!canWrite} />
                  <button className="btn" type="submit" disabled={!interactive || !shellCmd.trim()}>Run</button>
                </div>
              </div>
            </form>
            {shellOut && <pre className="log">{shellOut}</pre>}
          </div>

          <div className="card">
            <h3>Device info</h3>
            <dl className="kv">
              <dt>Device ID</dt><dd className="mono">{device.id}</dd>
              <dt>Engine</dt><dd>{device.engine}</dd>
              <dt>Host</dt><dd>{device.host_name || 'local runtime'}</dd>
              <dt>Android</dt><dd>{device.android_version}</dd>
              <dt>Resolution</dt><dd>{device.resolution || '—'}</dd>
              <dt>Desired state</dt><dd>{device.desired_state}</dd>
              <dt>Last seen</dt><dd>{fmtDate(device.last_seen)}</dd>
              <dt>Last action</dt><dd>{fmtDate(device.last_action_at)}</dd>
              <dt>Created</dt><dd>{fmtDate(device.created_at)}</dd>
              {device.last_error && (<><dt>Last error</dt><dd style={{ color: '#fca5a5' }}>{device.last_error}</dd></>)}
            </dl>
          </div>
        </div>
      </div>
    </div>
  )
}
