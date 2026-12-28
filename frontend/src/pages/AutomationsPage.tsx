import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../lib/api'
import type { Device, Group, Run, User, Workflow } from '../lib/types'
import { canOperate, fmtDate, fmtDuration, useLiveEvent } from '../lib/hooks'
import { Empty, errMsg, Loading, Modal, Notice, StatusBadge } from '../components/ui'

const ACTIONS = ['tap', 'swipe', 'text', 'key', 'wait', 'start_app', 'stop_app', 'shell', 'screenshot', 'appium_click', 'appium_type', 'appium_assert_text']
const TEMPLATES: Record<string, Record<string, unknown>> = {
  tap: { x: 540, y: 1200 },
  swipe: { x1: 540, y1: 1500, x2: 540, y2: 500, duration_ms: 300 },
  text: { text: 'hello' },
  key: { keycode: 4 },
  wait: { seconds: 2 },
  start_app: { package: 'com.android.settings' },
  stop_app: { package: 'com.android.settings' },
  shell: { command: 'getprop ro.build.version.release' },
  screenshot: {},
  appium_click: { using: 'accessibility id', value: 'Accessibility' },
  appium_type: { using: 'class name', value: 'android.widget.EditText', text: 'hello', clear: true },
  appium_assert_text: { text: 'Settings', timeout_s: 10 },
}

interface StepDraft { action: string; paramsText: string }

function WorkflowModal({ workflow, groups, onClose, onSaved }: { workflow: Workflow | null; groups: Group[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(workflow ? workflow.name : '')
  const [description, setDescription] = useState(workflow ? workflow.description : '')
  const [cron, setCron] = useState(workflow && workflow.schedule_cron ? workflow.schedule_cron : '')
  const [enabled, setEnabled] = useState(workflow ? workflow.enabled : true)
  const [groupId, setGroupId] = useState(workflow && workflow.target_group_id ? String(workflow.target_group_id) : '')
  const [steps, setSteps] = useState<StepDraft[]>(workflow ? workflow.steps.map((s) => ({ action: s.action, paramsText: JSON.stringify(s.params) })) : [{ action: 'wait', paramsText: JSON.stringify(TEMPLATES.wait) }])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const setStep = (i: number, patch: Partial<StepDraft>) => setSteps((prev) => prev.map((s, idx) => idx === i ? { ...s, ...patch } : s))
  const addStep = () => setSteps((prev) => [...prev, { action: 'tap', paramsText: JSON.stringify(TEMPLATES.tap) }])
  const removeStep = (i: number) => setSteps((prev) => prev.filter((_, idx) => idx !== i))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) { setError('Workflow name is required'); return }
    if (steps.length === 0) { setError('Add at least one step'); return }
    const parsed: { action: string; params: Record<string, unknown> }[] = []
    for (let i = 0; i < steps.length; i++) {
      let params: unknown
      try {
        params = steps[i].paramsText.trim() ? JSON.parse(steps[i].paramsText) : {}
      } catch {
        setError('Step ' + (i + 1) + ': parameters are not valid JSON')
        return
      }
      if (params === null || typeof params !== 'object' || Array.isArray(params)) {
        setError('Step ' + (i + 1) + ': parameters must be a JSON object, e.g. {"x": 540, "y": 1200}')
        return
      }
      parsed.push({ action: steps[i].action, params: params as Record<string, unknown> })
    }
    const base: Record<string, unknown> = {
      name: name.trim(), description: description.trim(), steps: parsed, enabled,
      target_group_id: groupId === '' ? null : Number(groupId),
    }
    if (cron.trim()) base.schedule_cron = cron.trim()
    if (workflow && !cron.trim()) base.clear_schedule = true
    setBusy(true)
    setError('')
    try {
      if (workflow) await api.updateWorkflow(workflow.id, base)
      else await api.createWorkflow(base)
      onSaved()
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={workflow ? 'Edit workflow' : 'New automation workflow'} onClose={onClose} wide>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <form onSubmit={submit}>
        <div className="grid-2">
          <div className="field"><label>Name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Settings smoke test" maxLength={120} required /></div>
          <div className="field"><label>Schedule (optional, 5-field cron, UTC)</label><input className="input mono" value={cron} onChange={(e) => setCron(e.target.value)} placeholder="0 3 * * * = daily at 03:00" /></div>
        </div>
        <div className="field"><label>Description</label><input className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What this workflow checks or does" maxLength={2000} /></div>
        <div className="grid-2">
          <div className="field">
            <label>Scheduled target group</label>
            <select className="input" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
              <option value="">None (manual runs only)</option>
              {groups.map((g) => <option key={g.id} value={String(g.id)}>{g.name} ({g.device_count})</option>)}
            </select>
          </div>
          <div className="field">
            <label>Enabled</label>
            <label className="row small" style={{ paddingTop: 8 }}>
              <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Workflow can be run and scheduled
            </label>
          </div>
        </div>
        <div className="section-title">Steps ({steps.length}) — executed in order on each selected device</div>
        {steps.map((s, i) => (
          <div key={i} className="step-row">
            <select className="input mono" value={s.action} onChange={(e) => setStep(i, { action: e.target.value, paramsText: JSON.stringify(TEMPLATES[e.target.value] || {}) })}>
              {ACTIONS.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <textarea className="input mono" rows={1} value={s.paramsText} onChange={(e) => setStep(i, { paramsText: e.target.value })} placeholder='{"x": 540, "y": 1200}' />
            <button type="button" className="btn small danger" onClick={() => removeStep(i)} disabled={steps.length === 1}>Remove</button>
          </div>
        ))}
        <button type="button" className="btn small" onClick={addStep}>+ Add step</button>
        <p className="small muted" style={{ marginTop: 12 }}>
          Actions: tap/swipe/text/key/wait/start_app/stop_app/shell/screenshot run over ADB. appium_click, appium_type and appium_assert_text use an Appium + UiAutomator2 server configured on the device host. 'shell' commands must pass the server-side allowlist. Optional "retries": 0-5 inside params re-runs the step after a failure.
        </p>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Saving…' : workflow ? 'Save changes' : 'Create workflow'}</button>
        </div>
      </form>
    </Modal>
  )
}

function RunModal({ workflow, groups, devices, onClose, onStarted }: { workflow: Workflow; groups: Group[]; devices: Device[]; onClose: () => void; onStarted: (count: number) => void }) {
  const [mode, setMode] = useState<'group' | 'devices'>('group')
  const [groupId, setGroupId] = useState(workflow.target_group_id ? String(workflow.target_group_id) : (groups[0] ? String(groups[0].id) : ''))
  const [ids, setIds] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const toggle = (id: string) => setIds((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const runs = mode === 'group'
        ? await api.runWorkflow(workflow.id, { group_id: Number(groupId) })
        : await api.runWorkflow(workflow.id, { device_ids: ids })
      onStarted(runs.length)
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={'Run "' + workflow.name + '"'} onClose={onClose}>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <form onSubmit={submit}>
        <div className="row" style={{ marginBottom: 12 }}>
          <label className="row small"><input type="radio" checked={mode === 'group'} onChange={() => setMode('group')} /> By group</label>
          <label className="row small"><input type="radio" checked={mode === 'devices'} onChange={() => setMode('devices')} /> Specific devices</label>
        </div>
        {mode === 'group' ? (
          groups.length === 0 ? <div className="small muted">No groups exist. Use "Specific devices" instead.</div> : (
            <div className="field">
              <label>Group</label>
              <select className="input" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
                {groups.map((g) => <option key={g.id} value={String(g.id)}>{g.name} ({g.device_count} device(s))</option>)}
              </select>
            </div>
          )
        ) : (
          <div style={{ maxHeight: 260, overflow: 'auto', border: '1px solid var(--border)', borderRadius: 10, padding: 8, marginBottom: 12 }}>
            {devices.map((d) => (
              <label key={d.id} className="row" style={{ padding: '5px 4px', justifyContent: 'flex-start', cursor: 'pointer' }}>
                <input type="checkbox" checked={ids.includes(d.id)} onChange={() => toggle(d.id)} />
                <span>{d.name}</span><StatusBadge status={d.status} />
              </label>
            ))}
          </div>
        )}
        <p className="small muted">Runs are queued and executed in parallel (bounded by MAX_PARALLEL_TASKS). A device must be running and reachable over ADB, otherwise its run fails with a clear error.</p>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy || (mode === 'group' ? !groupId : ids.length === 0)}>{busy ? 'Queueing…' : 'Run workflow'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function AutomationsPage({ user }: { user: User }) {
  const canWrite = canOperate(user.role)
  const [workflows, setWorkflows] = useState<Workflow[]>([])
  const [groups, setGroups] = useState<Group[]>([])
  const [devices, setDevices] = useState<Device[]>([])
  const [runs, setRuns] = useState<Run[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState<{ text: string; kind: 'error' | 'ok' | '' }>({ text: '', kind: '' })
  const [editing, setEditing] = useState<Workflow | null | 'new'>(null)
  const [running, setRunning] = useState<Workflow | null>(null)
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null)
  const [expandedLog, setExpandedLog] = useState('')

  const loadRuns = useCallback(async () => {
    try { setRuns(await api.runs(50)) } catch { /* ignore transient */ }
  }, [])

  const load = useCallback(async () => {
    try {
      const [w, g, d, r] = await Promise.all([api.workflows(), api.groups(), api.devices(), api.runs(50)])
      setWorkflows(w); setGroups(g); setDevices(d); setRuns(r); setError('')
    } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])
  useLiveEvent((evt) => { if (evt.type === 'run.updated') loadRuns() })

  useEffect(() => {
    if (!expandedRunId) return
    const current = runs.find((r) => r.id === expandedRunId)
    const refresh = async () => {
      try { const r = await api.run(expandedRunId); setExpandedLog(r.log || '(empty log)') } catch { /* ignore */ }
    }
    refresh()
    if (current && (current.status === 'running' || current.status === 'queued')) {
      const t = window.setInterval(refresh, 2000)
      return () => window.clearInterval(t)
    }
    return undefined
  }, [expandedRunId, runs])

  useEffect(() => {
    const anyActive = runs.some((r) => r.status === 'running' || r.status === 'queued')
    if (!anyActive) return
    const t = window.setInterval(loadRuns, 5000)
    return () => window.clearInterval(t)
  }, [runs, loadRuns])

  const removeWorkflow = async (w: Workflow) => {
    if (!window.confirm('Delete workflow "' + w.name + '"? Past runs are kept in the history.')) return
    try { await api.deleteWorkflow(w.id); setNotice({ text: 'Workflow deleted', kind: 'ok' }); await load() }
    catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  const toggleEnabled = async (w: Workflow) => {
    try { await api.updateWorkflow(w.id, { enabled: !w.enabled }); await load() }
    catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  const cancelRun = async (r: Run) => {
    try { await api.cancelRun(r.id); await loadRuns(); setNotice({ text: 'Cancellation requested for run ' + r.id.slice(0, 8), kind: 'ok' }) }
    catch (e) { setNotice({ text: errMsg(e), kind: 'error' }) }
  }

  if (loading) return <Loading />

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Automations</h1>
          <div className="sub">Reusable workflows (ADB + Appium/UiAutomator2), cron schedules, parallel execution and full run history.</div>
        </div>
        {canWrite && <button className="btn primary" onClick={() => setEditing('new')}>+ New workflow</button>}
      </div>
      <Notice text={error} kind="error" onClose={() => setError('')} />
      <Notice text={notice.text} kind={notice.kind} onClose={() => setNotice({ text: '', kind: '' })} />

      {workflows.length === 0 ? <Empty text="No workflows yet. Create one from simple steps like tap, text, wait, or Appium UI automation." /> : (
        <div className="devices-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))' }}>
          {workflows.map((w) => {
            const grp = groups.find((g) => g.id === w.target_group_id)
            return (
              <div key={w.id} className="card">
                <div className="row between">
                  <strong style={{ fontSize: 16 }}>{w.name}</strong>
                  <span className={'badge ' + (w.enabled ? 'badge-running' : 'badge-stopped')}>{w.enabled ? 'enabled' : 'disabled'}</span>
                </div>
                {w.description && <div className="small muted" style={{ marginTop: 4 }}>{w.description}</div>}
                <div className="steps-preview">
                  {w.steps.map((s, i) => <span key={i} className="chip mono">{i + 1}. {s.action}</span>)}
                </div>
                <div className="small muted" style={{ marginTop: 8 }}>
                  {w.schedule_cron ? ('Schedule: ' + w.schedule_cron + ' UTC' + (w.next_run_at ? ' · next ' + fmtDate(w.next_run_at) : '')) : 'Manual runs only'}
                  {grp ? ' · target: ' + grp.name : ''}
                </div>
                {canWrite && (
                  <div className="row" style={{ marginTop: 12 }}>
                    <button className="btn small primary" disabled={!w.enabled} onClick={() => setRunning(w)}>Run</button>
                    <button className="btn small" onClick={() => setEditing(w)}>Edit</button>
                    <button className="btn small ghost" onClick={() => toggleEnabled(w)}>{w.enabled ? 'Disable' : 'Enable'}</button>
                    <button className="btn small danger" onClick={() => removeWorkflow(w)}>Delete</button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      <div className="card" style={{ marginTop: 18 }}>
        <div className="row between" style={{ marginBottom: 8 }}>
          <h3 style={{ margin: 0 }}>Run history</h3>
          <button className="btn small ghost" onClick={loadRuns}>Refresh</button>
        </div>
        {runs.length === 0 ? <Empty text="No workflow runs yet." /> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Workflow</th><th>Device</th><th>Status</th><th>Trigger</th><th>Started</th><th>Duration</th><th /></tr></thead>
              <tbody>
                {runs.map((r) => (
                  <RunRow key={r.id} run={r} canWrite={canWrite} expanded={expandedRunId === r.id} log={expandedLog}
                    onToggle={() => setExpandedRunId(expandedRunId === r.id ? null : r.id)}
                    onCancel={() => cancelRun(r)} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {editing && <WorkflowModal workflow={editing === 'new' ? null : editing} groups={groups} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); setNotice({ text: 'Workflow saved', kind: 'ok' }); load() }} />}
      {running && <RunModal workflow={running} groups={groups} devices={devices} onClose={() => setRunning(null)} onStarted={(n) => { setRunning(null); setNotice({ text: 'Queued ' + n + ' run(s). Watch them in the run history below.', kind: 'ok' }); loadRuns() }} />}
    </div>
  )
}

function RunRow({ run, canWrite, expanded, log, onToggle, onCancel }: { run: Run; canWrite: boolean; expanded: boolean; log: string; onToggle: () => void; onCancel: () => void }) {
  return (
    <>
      <tr>
        <td>{run.workflow_name}<div className="small muted mono">{run.id.slice(0, 8)}</div></td>
        <td>{run.device_name}</td>
        <td><StatusBadge status={run.status} />{run.error && <div className="small" style={{ color: '#fca5a5', marginTop: 3 }}>{run.error}</div>}</td>
        <td>{run.trigger}</td>
        <td className="small">{fmtDate(run.started_at || run.created_at)}</td>
        <td className="small">{fmtDuration(run.started_at, run.finished_at)}</td>
        <td>
          <div className="row" style={{ gap: 6 }}>
            <button className="btn small ghost" onClick={onToggle}>{expanded ? 'Hide log' : 'Log'}</button>
            {canWrite && (run.status === 'queued' || run.status === 'running') && <button className="btn small danger" onClick={onCancel}>Cancel</button>}
          </div>
        </td>
      </tr>
      {expanded && (
        <tr><td colSpan={7}><pre className="log">{log || 'Loading log…'}</pre></td></tr>
      )}
    </>
  )
}
