export type Role = 'admin' | 'operator' | 'viewer'

export interface User {
  id: number
  email: string
  role: Role
  is_active: boolean
  created_at: string
}

export interface Device {
  id: string
  name: string
  host_id: number | null
  host_name: string | null
  engine: string
  adb_serial: string
  android_version: string
  status: string
  status_detail: string | null
  desired_state: string
  config: Record<string, unknown>
  cpu_cores: number | null
  memory_mb: number | null
  resolution: string | null
  last_seen: string | null
  last_error: string | null
  last_action_at: string | null
  created_at: string
  updated_at: string
}

export interface DeviceMetric {
  ts: string
  cpu_percent: number | null
  mem_used_mb: number | null
  mem_total_mb: number | null
  storage_used_mb: number | null
  storage_total_mb: number | null
  battery_level: number | null
  online: boolean
}

export interface Host {
  id: number
  name: string
  base_url: string
  appium_url: string | null
  status: string
  info: Record<string, unknown>
  last_seen: string | null
  created_at: string
  device_count: number
}

export interface Group {
  id: number
  name: string
  description: string
  device_ids: string[]
  device_count: number
  created_at: string
}

export interface WorkflowStep {
  action: string
  params: Record<string, unknown>
}

export interface Workflow {
  id: number
  name: string
  description: string
  steps: WorkflowStep[]
  schedule_cron: string | null
  enabled: boolean
  target_group_id: number | null
  next_run_at: string | null
  created_by: number | null
  created_at: string
  updated_at: string
}

export interface Run {
  id: string
  workflow_id: number | null
  workflow_name: string
  device_id: string | null
  device_name: string
  status: string
  trigger: string
  started_at: string | null
  finished_at: string | null
  error: string | null
  created_at: string
  log?: string
}

export interface AuditEntry {
  id: number
  ts: string
  user_email: string
  action: string
  target_type: string
  target_id: string
  detail: Record<string, unknown>
  ip: string
}

export interface DashboardSummary {
  total_devices: number
  running: number
  stopped: number
  starting: number
  offline: number
  error: number
  total_hosts: number
  hosts_online: number
  running_tasks: number
  failed_tasks_today: number
  passed_tasks_today: number
  avg_cpu_percent: number | null
  avg_mem_percent: number | null
  total_storage_used_mb: number | null
}

export interface ActionResult {
  ok: boolean
  message: string
  results?: { device_id: string; name: string | null; ok: boolean; message: string }[]
}

export interface CreateDevicePayload {
  name: string
  host_id: number | null
  engine: string
  android_version?: string | null
  config: Record<string, unknown>
  cpu_cores?: number | null
  memory_mb?: number | null
}

export interface LiveEvent {
  type: string
  data: any
  ts: string
}
