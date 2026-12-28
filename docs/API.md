# CloudPhoneFarm API (v1)

Base URL: `http://<backend>:8000/api/v1` — interactive docs at `/api/docs` (Swagger) and `/api/redoc`.

- **Auth**: `Authorization: Bearer <access_token>` on every route except `/health` and `/auth/login`.
- **Roles**: `admin` (everything), `operator` (devices, groups, workflows, runs), `viewer` (all GET routes except admin-only ones). Insufficient role → `403`.
- **Errors**: JSON `{"detail": "human readable message"}` with proper HTTP status (400 validation, 401 auth, 403 role, 404 missing, 409 conflict, 422 schema).
- **Tokens**: obtain via login; send as Bearer header. Expiry: `ACCESS_TOKEN_EXPIRE_MINUTES` (default 480). Five failed logins from the same email+IP lock the pair for 5 minutes.

## Auth

```bash
curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"your-password"}'
# => {"access_token":"eyJ...","token_type":"bearer","user":{"id":1,"email":"...","role":"admin","is_active":true,...}}

TOKEN=eyJ...
curl -s http://localhost:8000/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
```

## Users (admin)

| Method | Path | Body |
| --- | --- | --- |
| GET | `/users` | — |
| POST | `/users` | `{email, password (min 8), role}` |
| PATCH | `/users/{id}` | any of `{role, is_active, password}` |
| DELETE | `/users/{id}` | — (cannot delete yourself or the last active admin) |

## Hosts

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| GET | `/hosts` | user | All hosts with status, info, device_count |
| POST | `/hosts` | admin | `{name, base_url, token (min 8), appium_url?}` — performs a health check immediately |
| PATCH | `/hosts/{id}` | admin | `{appium_url}` |
| DELETE | `/hosts/{id}` | admin | Only when the host has no devices (409 otherwise) |
| POST | `/hosts/{id}/check` | admin | Re-probe agent health → `{ok, info, status}` |
| GET | `/hosts/{id}/devices/discover` | operator | Devices ADB currently sees on that host: `{host_id, devices:[{serial,state,details,managed}]}` |

## Devices

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| GET | `/devices?status=&host_id=` | user | List devices |
| POST | `/devices` | operator | Create device (see body below) |
| GET | `/devices/{id}` | user | One device |
| PATCH | `/devices/{id}` | operator | Rename (`{name}`) |
| POST | `/devices/{id}/action` | operator | `{action: "start" | "stop" | "restart" | "delete"}` |
| POST | `/devices/bulk` | operator | `{device_ids: [...], action}` |
| POST | `/devices/{id}/control` | operator | `{type, params}` (see below) |
| POST | `/devices/{id}/shell` | operator | `{command}` — must pass the allowlist |
| GET | `/devices/{id}/screenshot` | user | PNG image (`image/png`) |
| GET | `/devices/{id}/metrics?hours=1` | user | Metric history (hours 1–168) |
| GET | `/devices/{id}/metrics/latest` | user | Latest sample or `null` |
| GET | `/devices/{id}/runs?limit=25` | user | Automation runs for this device |

Create body:

```json
{
  "name": "Group 01 · Phone 1",
  "host_id": 1,
  "engine": "avd",
  "android_version": "14",
  "config": {"avd_name": "cpf_g1_01", "system_image": "system-images;android-34;google_apis;x86_64"},
  "cpu_cores": 2,
  "memory_mb": 2048
}
```

- `engine`: `avd` | `redroid` | `external` (`external` requires `config.serial`).
- `host_id` may be omitted only when `LOCAL_RUNTIME_ENABLED=true` and the backend runs on a machine with the Android SDK.
- Device `status` values: `new`, `starting`, `running`, `stopping`, `stopped`, `error`, `unknown`. `running` is only set after ADB reports the device and `sys.boot_completed=1`.

Control body (`type` / required `params`):

| type | params |
| --- | --- |
| `tap` | `{x, y}` |
| `swipe` | `{x1, y1, x2, y2, duration_ms?}` (clamped 50–10000 ms) |
| `text` | `{text}` (max 2000 chars, escaped for ADB input) |
| `key` | `{keycode}` (0–400) |
| `key_back`, `key_home`, `key_recents`, `key_enter` | — |
| `open_app` | `{package, activity?}` |
| `close_app` | `{package}` |
| `shell` | `{command}` — allow-listed prefixes only; shell metacharacters (semicolon, ampersand, pipe, dollar, angle brackets, backtick, backslash, newlines) rejected |

## Groups

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| GET | `/groups` | user | Groups with `device_ids` and `device_count` |
| POST | `/groups` | operator | `{name, description?, device_ids: []}` |
| PATCH | `/groups/{id}` | operator | any of `{name, description, device_ids}` |
| DELETE | `/groups/{id}` | operator | Deletes the group, not the devices |
| POST | `/groups/{id}/action` | operator | `{action: "start" | "stop" | "restart"}` → `{ok, message: "3/3 succeeded", results: [...]}` |

## Workflows, runs and schedules

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| GET | `/workflows` | user | List workflows |
| POST | `/workflows` | operator | Create (validated) |
| GET | `/workflows/{id}` | user | One workflow |
| PATCH | `/workflows/{id}` | operator | Update; `clear_schedule: true` removes the cron |
| DELETE | `/workflows/{id}` | operator | Delete (past runs are kept) |
| POST | `/workflows/{id}/run` | operator | `{device_ids?: [...]}` or `{group_id}` → list of queued runs |
| GET | `/runs?limit=&workflow_id=&device_id=&status=` | user | Run history (max 200) |
| GET | `/runs/{id}` | user | Run detail incl. `log` |
| POST | `/runs/{id}/cancel` | operator | Cancel queued/running run |

Create/update body:

```json
{
  "name": "Settings smoke test",
  "description": "Open Settings, assert title, screenshot",
  "steps": [
    {"action": "start_app", "params": {"package": "com.android.settings"}},
    {"action": "wait", "params": {"seconds": 2}},
    {"action": "appium_assert_text", "params": {"text": "Settings", "timeout_s": 10, "retries": 2}},
    {"action": "screenshot", "params": {}}
  ],
  "schedule_cron": "0 3 * * *",
  "enabled": true,
  "target_group_id": 1
}
```

**Step actions** (validated by `app/workflow_spec.py`; unknown actions or parameters are rejected with 422):

| action | required params | optional |
| --- | --- | --- |
| `tap` | `x`, `y` | — |
| `swipe` | `x1`, `y1`, `x2`, `y2` | `duration_ms` |
| `text` | `text` | — |
| `key` | `keycode` | — |
| `wait` | `seconds` (0–3600) | — |
| `start_app` | `package` | `activity` |
| `stop_app` | `package` | — |
| `shell` | `command` | — |
| `screenshot` | — | — |
| `appium_click` | `using`, `value` | — |
| `appium_type` | `using`, `value`, `text` | `clear` (bool, default false) |
| `appium_assert_text` | `text` | `timeout_s` (default 10) |

Every step also accepts `retries` (0–5) and `description` (string). `using` must be one of `accessibility id`, `id`, `xpath`, `class name`, `-android uiautomator`.
Cron: 5-field expression in **UTC**; runs are created for every device of `target_group_id` when due (a workflow without a target group still computes `next_run_at` but enqueues nothing).
Run status: `queued` → `running` → `passed` | `failed` | `cancelled`. `trigger` is `manual` or `schedule`. Concurrency is capped by `MAX_PARALLEL_TASKS`.

## Dashboard & audit

- `GET /dashboard` — counts (total/running/stopped/starting/offline/error devices, hosts, running tasks, passed/failed today) and averages (CPU %, memory %, storage used MB).
- `GET /audit?action=&limit=` — admin only, newest first, max 500.

## Health

`GET /api/v1/health` (no auth) → `{"status":"ok","app":"CloudPhoneFarm","version":"0.1.0"}`.

## WebSockets

Both endpoints authenticate via query parameter because browsers cannot set headers on WebSocket upgrades: `?token=<access_token>`.

| Path | Direction | Payload |
| --- | --- | --- |
| `/api/v1/ws/events` | server → client | JSON `{"type": "device.updated" | "device.created" | "device.deleted" | "host.updated" | "run.updated" | ..., "data": {...}, "ts": "..."}`; client may send `ping` |
| `/api/v1/ws/devices/{id}/screen` | server → client | Binary PNG frames (first frame immediately, then every ~0.8 s while the device is `running`); JSON error frame when the device is not running |

```js
const token = localStorage.getItem('cpf_token')
const ws = new WebSocket(location.origin.replace(/^http/, 'ws') + '/api/v1/ws/events?token=' + token)
ws.onmessage = (e) => console.log(JSON.parse(e.data))
```
