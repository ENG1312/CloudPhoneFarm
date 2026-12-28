# Implemented vs planned

This file is the source of truth for what the code in this repository actually does. If something is not listed as **Implemented**, do not assume it works.

Legend: **Implemented** = code exists in this repo end-to-end · **Partial** = code exists with the stated limits · **Planned** = not built yet.

## Platform & security

| Capability | Status | Notes |
| --- | --- | --- |
| JWT login (HS256), Argon2id password hashing, expiry | Implemented | `app/security.py`, `app/routers/auth.py` |
| Roles admin / operator / viewer enforced on every route | Implemented | FastAPI dependencies in `app/deps.py` |
| Login brute-force lockout | Implemented | 8 failures per email+IP within 300 s -> HTTP 429 |
| Bootstrap admin on empty users table | Implemented | env-driven, opt-in, never a baked-in default credential |
| Audit log of mutations, controls, automations, logins | Implemented | admin-only GET + dashboard page |
| User management (create / role change / deactivate / delete) | Implemented | last-active-admin and self-delete protections |
| Two-factor auth, SSO/OIDC, API keys for automation clients | Planned | — |
| Per-host token rotation endpoint | Planned | delete + re-register host to change the token today |
| Login rate limiting beyond the email+IP lockout | Planned | rely on reverse proxy for now |

## Devices & hosts

| Capability | Status | Notes |
| --- | --- | --- |
| Host agent (token-protected HTTP) with health, ADB discovery, provision, start/stop/remove/connect, state, metrics, screenshot, control, shell | Implemented | `agent/cpf_agent/main.py` |
| Register / list / check / delete hosts, per-host Appium URL | Implemented | token never returned by the API |
| AVD engine (create AVD, headless boot, boot-complete check, emu kill) | Implemented | needs Android SDK + KVM on the agent host |
| Redroid engine (Docker container per device, `adb connect`) | Partial | driver implemented; requires a Redroid-capable kernel (binder/ashmem) and Docker on the host; not exercised in CI |
| External devices (attach an ADB device you already run) | Implemented | observe & control only; power actions return 409 |
| Port allocation 5554–5680 per host (even console ports) | Implemented | unique `(host_id, adb_serial)` constraint |
| State reconciliation from real ADB state | Implemented | poller loop; `running` only after `sys.boot_completed=1`; boot/stop timeouts produce `error` with the real reason |
| Local runtime on the backend machine (`LOCAL_RUNTIME_ENABLED=true`) | Partial | code path exists (`LocalAdapter`); needs Android SDK/Docker on that machine; off in the default compose stack |
| Device rename, delete, bulk actions | Implemented | `PATCH/DELETE /devices/{id}`, `POST /devices/bulk` |
| Live screen stream in the browser (WebSocket, PNG frames ~0.8 s) | Implemented | binary frames from `adb exec-out screencap -p`; only while device is `running` |
| Tap, swipe, text, key events, open/close app, allow-listed shell | Implemented | validated on backend and agent (`cpf_runtime/control.py`) |
| Metrics: CPU %, memory, storage, battery (sampled, stored, retention-pruned) | Implemented | latest + history endpoints; charts are basic |
| Network / per-process metrics, logcat streaming | Planned | — |

## Groups

| Capability | Status | Notes |
| --- | --- | --- |
| Group CRUD with device assignment | Implemented | |
| Group-wide start / stop / restart with per-device result list | Implemented | `POST /groups/{id}/action` |
| One-click workflow run on a group | Implemented | from Groups page or Automations run dialog |

## Automations

| Capability | Status | Notes |
| --- | --- | --- |
| Workflow CRUD, strict step validation (12 actions, ranges, retries 0–5) | Implemented | `app/workflow_spec.py` returns 422 with the offending step/param |
| ADB steps: tap, swipe, text, key, wait, start_app, stop_app, shell, screenshot | Implemented | screenshot step captures and logs the PNG size only — no artifact storage yet |
| Appium / UiAutomator2 steps: click, type text, assert text in page source | Implemented | W3C WebDriver client (`app/services/appium.py`); requires Appium 2 + UiAutomator2 reachable on the host |
| Manual run on devices or a group, parallel tasks | Implemented | global `asyncio.Semaphore` sized by `MAX_PARALLEL_TASKS` (default 8); waiting runs stay `queued` |
| Run history, live log, cancel, per-device run list | Implemented | logs committed per step, capped at 50 000 chars |
| Cron schedules (UTC, 5-field) with next-run display | Implemented | scheduler tick every 15 s; invalid cron disables the workflow |
| Drag-and-drop designer, conditionals/loops, data-driven test sets, assertions library | Planned | builder is a step list with JSON params |
| Artifact storage (screenshots, videos, reports), JUnit export | Planned | — |
| APK upload/library, install via UI | Planned | `install_apk` exists in the ADB client but is not exposed yet |
| Run queue persistence across backend restarts | Not implemented | queued/running tasks live in-process; after a restart cancel and re-run (see Troubleshooting) |

## Dashboard

| Page | Status | Notes |
| --- | --- | --- |
| Login | Implemented | JWT in localStorage, redirect on 401 |
| Devices dashboard (stats, filters, live thumbnails, create device modal, bulk actions) | Implemented | |
| Device detail (live screen, controls incl. keypad, shell console, metrics, runs) | Implemented | |
| Groups | Implemented | CRUD modal, group actions, workflow run |
| Automations (workflow builder, run dialog, run history with live log) | Implemented | |
| Hosts (admin) | Implemented | register, check, discover + import external, remove |
| Team (admin) | Implemented | roles, activate/deactivate, delete |
| Audit (admin) | Implemented | client-side filter over latest entries |
| Frontend automated tests, i18n, light theme | Planned | production build is type-checked by `tsc` only |

## Deployment & operations

| Capability | Status | Notes |
| --- | --- | --- |
| Docker Compose stack (backend + frontend, optional agent profile) | Implemented | `docker-compose.yml` |
| Dockerfiles for backend, frontend, agent | Implemented | |
| `.env.example` covering every setting | Implemented | |
| Install scripts: Android SDK setup, native agent install + systemd unit, secrets generator, dev runner | Implemented | Linux only |
| GitHub Actions CI (pytest, compileall, frontend build) | Implemented | `.github/workflows/ci.yml` |
| Automated database migrations (Alembic) | Planned | tables auto-created; schema changes are manual |
| PostgreSQL driver / tested PostgreSQL support | Planned | `DATABASE_URL` is a plain SQLAlchemy URL; only SQLite is bundled |
| Redis event bus, multiple control-plane replicas | Planned | EventHub and task registry are in-process |
| Object storage for artifacts, Prometheus metrics, Grafana | Planned | |
| Kubernetes / Helm chart, host autoscaling | Planned | step 3 of the scaling path in ARCHITECTURE.md |
| Backups, log rotation, monitoring | Partial | Docker volume backup is documented; no automated jobs |

## Explicit non-goals

Fake engagement, spam, ad fraud, CAPTCHA bypass, device-fingerprint spoofing for evasion, or any automation of accounts/devices the operator is not authorised to use. Workflow actions are limited to UI interaction, app lifecycle, screenshots, allow-listed read commands and standard test automation via Appium.
