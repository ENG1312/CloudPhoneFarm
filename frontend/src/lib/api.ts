import type {
  ActionResult, AuditEntry, CreateDevicePayload, DashboardSummary, Device, DeviceMetric, Group, Host,
  LiveEvent, Run, User, Workflow, WorkflowStep,
} from './types'

const API_BASE = ((import.meta.env.VITE_API_URL as string | undefined) || '').replace(/\/$/, '')
const TOKEN_KEY = 'cpf_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers: Record<string, string> = {}
  if (options.body) headers['Content-Type'] = 'application/json'
  if (token) headers['Authorization'] = 'Bearer ' + token
  let res: Response
  try {
    res = await fetch(API_BASE + path, { ...options, headers })
  } catch (e) {
    throw new ApiError(0, 'Network error: the control plane is unreachable')
  }
  if (res.status === 401 && !path.endsWith('/auth/login')) {
    setToken(null)
    if (!window.location.pathname.startsWith('/login')) window.location.href = '/login'
  }
  if (!res.ok) {
    let detail = res.statusText || 'Request failed'
    try {
      const body = await res.json()
      if (body && typeof body.detail === 'string') detail = body.detail
      else if (body && body.detail) detail = JSON.stringify(body.detail)
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

function post<T>(path: string, body: unknown, method = 'POST'): Promise<T> {
  return request<T>(path, { method, body: JSON.stringify(body) })
}

export const api = {
  login: (email: string, password: string) =>
    post<{ access_token: string; user: User }>('/api/v1/auth/login', { email, password }),
  me: () => request<User>('/api/v1/auth/me'),
  dashboard: () => request<DashboardSummary>('/api/v1/dashboard'),

  devices: () => request<Device[]>('/api/v1/devices'),
  device: (id: string) => request<Device>('/api/v1/devices/' + encodeURIComponent(id)),
  createDevice: (payload: CreateDevicePayload) => post<Device>('/api/v1/devices', payload),
  deviceAction: (id: string, action: string) =>
    post<ActionResult>('/api/v1/devices/' + encodeURIComponent(id) + '/action', { action }),
  bulkAction: (device_ids: string[], action: string) =>
    post<ActionResult>('/api/v1/devices/bulk', { device_ids, action }),
  control: (id: string, type: string, params: Record<string, unknown>) =>
    post<{ ok: boolean; output: string }>('/api/v1/devices/' + encodeURIComponent(id) + '/control', { type, params }),
  shell: (id: string, command: string) =>
    post<{ ok: boolean; output: string }>('/api/v1/devices/' + encodeURIComponent(id) + '/shell', { command }),
  latestMetric: (id: string) =>
    request<DeviceMetric | null>('/api/v1/devices/' + encodeURIComponent(id) + '/metrics/latest'),
  deviceRuns: (id: string) => request<Run[]>('/api/v1/devices/' + encodeURIComponent(id) + '/runs'),
  screenshotBlobUrl: async (id: string): Promise<string> => {
    const res = await fetch(API_BASE + '/api/v1/devices/' + encodeURIComponent(id) + '/screenshot', {
      headers: { Authorization: 'Bearer ' + (getToken() || '') },
    })
    if (!res.ok) throw new ApiError(res.status, 'screenshot failed')
    return URL.createObjectURL(await res.blob())
  },

  groups: () => request<Group[]>('/api/v1/groups'),
  createGroup: (payload: { name: string; description: string; device_ids: string[] }) =>
    post<Group>('/api/v1/groups', payload),
  updateGroup: (id: number, payload: { name?: string; description?: string; device_ids?: string[] }) =>
    post<Group>('/api/v1/groups/' + id, payload, 'PATCH'),
  deleteGroup: (id: number) => request<{ ok: boolean }>('/api/v1/groups/' + id, { method: 'DELETE' }),
  groupAction: (id: number, action: string) =>
    post<ActionResult>('/api/v1/groups/' + id + '/action', { action }),

  workflows: () => request<Workflow[]>('/api/v1/workflows'),
  createWorkflow: (payload: Record<string, unknown>) => post<Workflow>('/api/v1/workflows', payload),
  updateWorkflow: (id: number, payload: Record<string, unknown>) =>
    post<Workflow>('/api/v1/workflows/' + id, payload, 'PATCH'),
  deleteWorkflow: (id: number) => request<{ ok: boolean }>('/api/v1/workflows/' + id, { method: 'DELETE' }),
  runWorkflow: (id: number, payload: { device_ids?: string[]; group_id?: number }) =>
    post<Run[]>('/api/v1/workflows/' + id + '/run', payload),
  runs: (limit = 50) => request<Run[]>('/api/v1/runs?limit=' + limit),
  run: (id: string) => request<Run>('/api/v1/runs/' + encodeURIComponent(id)),
  cancelRun: (id: string) => post<Run>('/api/v1/runs/' + encodeURIComponent(id) + '/cancel', {}),

  hosts: () => request<Host[]>('/api/v1/hosts'),
  createHost: (payload: { name: string; base_url: string; token: string; appium_url?: string | null }) =>
    post<Host>('/api/v1/hosts', payload),
  updateHost: (id: number, payload: { appium_url?: string | null }) =>
    post<Host>('/api/v1/hosts/' + id, payload, 'PATCH'),
  deleteHost: (id: number) => request<{ ok: boolean }>('/api/v1/hosts/' + id, { method: 'DELETE' }),
  checkHost: (id: number) => post<{ ok: boolean; info: Record<string, unknown>; status: string }>('/api/v1/hosts/' + id + '/check', {}),
  discoverHost: (id: number) =>
    request<{ host_id: number; devices: { serial: string; state: string; details: Record<string, string>; managed: boolean }[] }>(
      '/api/v1/hosts/' + id + '/devices/discover'),

  audit: (limit = 200) => request<AuditEntry[]>('/api/v1/audit?limit=' + limit),

  users: () => request<User[]>('/api/v1/users'),
  createUser: (payload: { email: string; password: string; role: string }) => post<User>('/api/v1/users', payload),
  updateUser: (id: number, payload: Record<string, unknown>) =>
    post<User>('/api/v1/users/' + id, payload, 'PATCH'),
  deleteUser: (id: number) => request<{ ok: boolean }>('/api/v1/users/' + id, { method: 'DELETE' }),
}

export function wsUrl(path: string): string {
  const base = API_BASE || window.location.origin
  return base.replace(/^http/, 'ws') + path
}
