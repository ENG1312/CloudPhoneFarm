# Architecture

## Components

| Component | Path | Role |
| --- | --- | --- |
| Dashboard | `frontend/` | React 18 + TypeScript + Vite single-page app. Dark responsive UI: Devices, Device detail (live screen + controls), Groups, Automations, Hosts, Team, Audit. Talks only to `/api/` (REST + WebSockets). |
| Control plane | `backend/` | FastAPI app: JWT auth & RBAC, REST API, WebSocket hub, device lifecycle service, state/metrics/health polling loops, cron scheduler, automation engine, audit log. Stores state in SQLite (SQLAlchemy 2). |
| Shared runtime | `runtime/cpf_runtime/` | Pure-Python, dependency-free library: `AdbClient` (subprocess wrapper with timeouts), `AvdDriver`, `RedroidDriver`, structured control validation (`execute_control`, `validate_shell_command`), metric parsers. Installed in both backend and agent images. |
| Host agent | `agent/cpf_agent/` | FastAPI service on each emulator host. Token auth (`X-Agent-Token`). Runs ADB/emulator/Docker on request from the control plane; reports real device state. |
| Frontend proxy | `frontend/nginx.conf` | Serves the built SPA and reverse-proxies `/api/` including WebSocket upgrades to the backend container. |

## Request flow

```
Browser ──REST──▶ nginx ──▶ FastAPI router ──▶ service ──▶ host adapter ──HTTP──▶ agent ──▶ adb / emulator / docker
   ▲                                                                                    
   └──────────── WebSocket /api/v1/ws/events ◀── EventHub.publish() from loops & services
```

- **Host adapters** (`app/services/hosts.py`): `HttpHostAdapter` calls the agent REST API with `httpx.AsyncClient` and the host's token; `LocalAdapter` speaks to ADB/AVD/Docker in-process and is only used when a device has no host and `LOCAL_RUNTIME_ENABLED=true`.
- **Event hub** (`app/events.py`): in-process pub/sub. Mutations call `publish(type, data)`, which fans out to every authenticated `/api/v1/ws/events` socket. The dashboard turns these into DOM CustomEvents consumed by `useLiveEvent()` hooks.
- **Polling loops** (`app/services/poller.py`, started in the FastAPI lifespan):
  - `state_loop` (every `POLL_INTERVAL_SECONDS`): for devices in `starting` / `running` / `stopping`, asks the host for the real state and updates status, android version, resolution, last_seen, last_error.
  - `metrics_loop` (every `METRICS_INTERVAL_SECONDS`): samples CPU/memory/storage/battery for running devices, stores a `DeviceMetric` row, deletes rows older than `METRICS_RETENTION_HOURS`.
  - `health_loop` (every `HOST_HEALTH_INTERVAL_SECONDS`): agent health checks, marks hosts online/offline.
  - `scheduler_loop` (every 15 s): computes and fires cron schedules.

## Device lifecycle state machine

```
            create                start                 ADB device + boot_completed=1
  (none) ───────────▶ new ──────────────▶ starting ────────────────────────────────▶ running
                       │                     │                                         │
                       │ delete              │ error / BOOT_TIMEOUT                    │ stop
                       ▼                     ▼                                         ▼
                    (removed)             error ◀──────────── stop fails ──────── stopping ──▶ stopped
```

- `starting` is optimistic only in the sense that a start request was accepted and the emulator process was launched. The transition to `running` is performed exclusively by the state poller after ADB reports the device in state `device` and `getprop sys.boot_completed` returns `1`.
- Every status change from a poll is derived from a live ADB query; no timer or placeholder flips a device to running.
- Ports: `allocate_port` picks a free even console port in 5554–5680 per host and reserves it in the unique (host_id, adb_serial) constraint.
- External devices (`engine=external`) can only be observed and controlled; start/stop/restart return 409.

## Data model (SQLAlchemy)

| Table | Key fields | Notes |
| --- | --- | --- |
| `users` | id, email (unique), hashed_password (Argon2id), role, is_active | Bootstrap admin created when table is empty |
| `hosts` | id, name (unique), base_url, token, appium_url, status, info_json, last_seen | token stored server-side, never returned by the API |
| `devices` | id (uuid hex), name, host_id FK, engine, adb_serial, android_version, status, status_detail, desired_state, config_json, cpu_cores, memory_mb, resolution, last_seen, last_error, last_action_at | unique (host_id, adb_serial) |
| `device_metrics` | id, device_id FK, ts, cpu_percent, mem_used_mb, mem_total_mb, storage_used_mb, storage_total_mb, battery_level, online | pruned by retention |
| `groups` | id, name, description; M2M `group_devices` | group actions fan out per device |
| `workflows` | id, name, description, steps_json, schedule_cron, enabled, target_group_id, next_run_at, created_by | steps validated on write |
| `automation_runs` | id (uuid hex), workflow_id, workflow_name, device_id, device_name, status, trigger, log, error, started_at, finished_at, created_at | names snapshotted so history survives deletions |
| `audit_logs` | id, ts, user_email, action, target_type, target_id, detail_json, ip | admin-read-only |

All timestamps are naive UTC (`utcnow()`) and serialised as ISO-8601 strings.

## Automation engine

`backend/app/services/engine.py` (see file header for the authoritative code):

1. `enqueue_run` creates an `AutomationRun` (status `queued`) per device, commits, and schedules an asyncio task. Active tasks are tracked in a module-level registry keyed by run id.
2. The task loads a fresh DB session, marks `running`, opens the right adapter for the device's host, and verifies the device is really in ADB state `device` (otherwise the run fails immediately with a clear message).
3. Each step is executed by `WorkflowRunner._dispatch`: ADB steps call the adapter's `control` (same validation code path as the UI buttons), Appium steps lazily create a W3C session (`AppiumClient`, UiAutomator2) on the host's Appium URL and reuse it for the rest of the run.
4. `retries` on a step re-runs it after a failure (0–5). Every step appends a timestamped line to the run log, which is committed incrementally so the dashboard can follow it live.
5. On success → `passed`; on any step error → `failed` with the error message in `error` and at the end of the log; cancellation (task cancel or cancel endpoint) → `cancelled`. Appium sessions are always quit and adapters closed in `finally`.
6. Every state change publishes `run.updated`. A module-level `asyncio.Semaphore` sized by `MAX_PARALLEL_TASKS` (default 8) is shared by all run tasks: a task waits in status `queued` until it holds a slot, so at most that many workflows execute simultaneously across the whole control plane.

## Scheduler

`scheduler_tick` runs every 15 s: for enabled workflows with a cron, the first tick after creation stores `next_run_at` (first matching time after now, UTC). When `next_run_at ≤ now` it advances `next_run_at` and enqueues one run per device in `target_group_id` (trigger `schedule`). Invalid cron expressions disable the workflow with a log warning instead of crashing the loop.

## Security model

- **Authentication**: OAuth2-style password grant implemented manually: `POST /auth/login` verifies Argon2id hash, returns HS256 JWT with _BTsub` = user id, _BTrole`, _BTexp`. Invalid credentials and unknown e-mails are indistinguishable (401 same message); 8 failures per (email, IP) within 300 s lock further attempts.
- **Authorisation**: FastAPI dependencies `require_admin` / `require_operator` / `get_current_user` guard every route; inactive users are rejected on each request.
- **Command safety**: only structured controls plus allow-listed shell prefixes; validation happens in `cpf_runtime/control.py` on the backend and again in the agent; metacharacters rejected before any subprocess call; all subprocess calls use argument arrays (no shell=True).
- **WebSocket auth**: token in query string (browser limitation), validated with the same JWT decoder; rejected sockets are closed before accept.
- **Audit**: `record_audit` writes action, actor e-mail, target, detail and client IP; logins (success and failure) are recorded too.
- **Secrets**: only in environment variables / `.env` (git-ignored). Host tokens are never serialised to clients.

## Why these choices

- **Agents instead of SSH/remote ADB**: one narrow, authenticated HTTP surface per host; no inbound ports on emulator machines; same code path for local and remote hosts; easy to firewall.
- **Shared runtime package**: the backend could trust itself and the agent could trust the backend, but both enforcing the same allowlist in one library removes drift.
- **SQLite first**: zero-ops single-file database with WAL for a single control-plane instance; the ORM layer keeps a PostgreSQL move straightforward, migrations are planned.
- **No fake state**: a farm that reports devices as running when they are not is worse than no farm; every transition is evidence-based.

## Scaling path

1. **More devices** → add hosts; each host runs one agent and N emulators (bounded by RAM/CPU). Register and group them in the dashboard.
2. **More automation load** → raise `MAX_PARALLEL_TASKS`, add hosts; runs fan out per device.
3. **Multiple control-plane instances** (planned) → move to PostgreSQL + Redis (shared event bus and task queue) and externalise scheduled work.
4. **Large fleets** (planned) → object storage for screenshots/artifacts, Prometheus metrics, Kubernetes/Helm with autoscaled Redroid hosts.
