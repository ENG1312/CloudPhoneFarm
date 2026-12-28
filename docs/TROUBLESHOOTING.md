# Troubleshooting

## Login & accounts

**"Invalid email or password" right after first start**
The bootstrap admin is only created when the users table is empty and both `INITIAL_ADMIN_EMAIL` and `INITIAL_ADMIN_PASSWORD` are set (password ≥ 8 chars, e-mail lower-cased). Check _BTdocker compose logs backend | grep -i admin`. If you started once without them, the table is still empty → set them and restart. If a user already exists, changing the env vars does nothing (by design).

**"Too many failed login attempts"**
Eight failures for the same e-mail + IP within five minutes lock that pair for five minutes. Wait, or restart the backend container.

**Locked out of the only admin account**
Redeploy with a fresh volume (loses data) or create a new admin directly:

```bash
docker compose exec backend python -c "
from app.database import SessionLocal
from app.models import User
from app.security import hash_password
db = SessionLocal()
db.add(User(email='newadmin@example.com', hashed_password=hash_password('ChangeThisNow123'), role='admin', is_active=True))
db.commit(); print('created')
"
```

**Everything returns 401 after a restart**
_SECRET_KEY_ changed or was unset in development (ephemeral key). Set a fixed `SECRET_KEY` in `.env` and log in again.

**Backend refuses to start: "SECRET_KEY is not set"**
`ENVIRONMENT=production` requires an explicit key: `openssl rand -hex 48` → `SECRET_KEY` in `.env`. Docker Compose also refuses to start while `SECRET_KEY` is empty.

## Hosts & agent

**Host status offline / Check returns ok=false**
On the emulator host:

```bash
curl -v -H "X-Agent-Token: <AGENT_TOKEN>" http://127.0.0.1:9100/api/v1/health
sudo systemctl status cpf-agent ; sudo journalctl -u cpf-agent -n 100
```

- Connection refused → agent not running or bound to 127.0.0.1. The systemd unit uses `--host 0.0.0.0`; for manual runs pass the same flag.
- 401 → token mismatch between `agent.env` and the value registered in the dashboard (trailing spaces count; `.env` quoting is not stripped by the agent, so no quotes around values).
- Timeout from the backend container → firewall/security group blocks TCP 9100, or the agent is on a different network. Test from inside: _BTdocker compose exec backend python -c "import httpx;print(httpx.get('http://HOST:9100/api/v1/health').status_code)"` (expect 401 without token = reachable).
- Check the **info** badges in the Hosts table: `ADB ✗` → install platform-tools or fix `ADB_PATH`; `AVD ✗` → fix `EMULATOR_PATH` / `AVDMANAGER_PATH` and ensure the agent user can execute them (the SDK must be readable by the service user; `/root/android-sdk` is not).

**Discover shows no devices**
ADB on the host must list them: run `adb devices -l` as the agent user. External devices created by other people's ADB servers need `adb connect host:port` — the agent does that automatically when you attach a serial containing a colon.

## Emulators

**Device stays on `starting` then goes to `error`**
The real reason is in the device row (_BTlast_error`) and in the agent log. Common causes:

- _BT/dev/kvm` missing or not accessible → `ls -l /dev/kvm`, add the agent user to group `kvm`, enable VT-x/AMD-V in BIOS (or nested virtualisation on a VM).
- System image missing → `avdmanager list target` / re-run `scripts/setup-android-sdk.sh`; `system_image` in device config must be installed on that host.
- Timeout too short for a slow host → raise `BOOT_TIMEOUT_SECONDS` (default 180).
- AVD definition missing → the agent provisions it on start; check permissions on `~/.android/avd` for the service user (home directory must be readable/traversable).
- Disk full → each AVD needs 2–4 GB.

**Stop takes long / device stuck stopping**
The agent sends `adb emu kill` and waits up to `STOP_TIMEOUT_SECONDS` (default 45). If the emulator process is frozen, kill it on the host (_BTpkill -f qemu-system`) — the state loop will reconcile the device to stopped/offline.

**Device shows offline/error while the emulator host is up**
ADB sees a stale serial. Use **Restart**; if it persists, run `adb kill-server && adb start-server` on the host and **Check** the host again.

## Live screen & control

**Live screen shows "device is not running"**
Streaming is only attempted for devices in status `running`; nothing is simulated. Start the device first and wait for `running`.

**Live screen stays black / no frames**
- Confirm ADB screencap works on the host: _BTadb -s emulator-5554 exec-out screencap -p > /tmp/s.png && file /tmp/s.png`.
- If you deploy behind your own reverse proxy, forward WebSocket upgrades for `/api/v1/ws/` (the bundled nginx does).
- A socket token that expired closes the stream; log out and in again.
- Frames are throttled by `SCREEN_STREAM_INTERVAL_SECONDS` (default 0.8 s) and each frame is a fresh PNG; heavy emulator load slows it down.

**Tap lands on the wrong place**
Coordinates are device pixels (1080×2400 for a Pixel 6 profile). Check the resolution badge in the device header. If the emulator window is rotated, coordinates follow the current orientation of `wm size`.

**"command is not allowed by the configured shell allowlist"**
Add the prefix to `ADB_SHELL_ALLOWLIST` on the backend **and** in the agent environment, restart both. Commands containing shell metacharacters are never accepted.

## Automations

**422 on workflow save**
The message names the step and parameter. Valid actions and parameters are listed in [API.md](API.md#workflows-runs-and-schedules). Common mistakes: `{"seconds": "2"}` (string instead of number), unknown parameter names, `using` not in the allowed locator list.

**Run failed: "Device '…' is not running (ADB state: …)"**
The engine refuses to drive a device that ADB does not currently see. Start it and wait for `running`.

**Appium step failed: "Appium is not configured for host …"**
Set the Appium URL on the host (Hosts → edit via API `PATCH /hosts/{id}`, or re-register with the appium_url field) and run Appium 2 + UiAutomator2 on that machine, reachable from the backend. `appium_click`/`appium_type` fail with the WebDriver error message otherwise (e.g. element not found within the implicit wait).

**Scheduled workflow did not run**
- Cron is 5 fields, interpreted in **UTC**.
- The workflow must be enabled and have a target group with devices.
- `next_run_at` is computed on the first scheduler tick after saving (≤15 s later) and shown on the workflow card; the run fires on the first tick at or after that time.
- After a restart, schedules are recomputed from the stored cron.

**Run stays queued**
If many runs are active, new ones legitimately wait for a free slot (`MAX_PARALLEL_TASKS`, default 8). Otherwise:
The task registry is in-process; if the backend was restarted while a run was queued, cancel it (POST `/runs/{id}/cancel`) and start it again. A run that cannot start because the device is not running fails fast rather than staying queued.

## Database & deployment

**"database is locked" / "unable to open database file"**
Run exactly one backend instance against a SQLite file; don't point two stacks at the same volume. On compose the DB lives in the `cpf_data` volume mounted at `/data` — the container user must be able to write there (it is created with the right ownership in the image).

**Frontend loads but /api calls 502**
The frontend container proxies to `http://backend:8000` inside the compose network. If you changed the compose project name or run the frontend outside compose, build with `VITE_API_URL` pointing to your API origin instead, and set `CORS_ORIGINS` accordingly.

**CORS errors with a split deployment**
Add the exact dashboard origin (scheme + host + port) to `CORS_ORIGINS`, restart backend.

**Ports already in use**
Change `FRONTEND_PORT` / `BACKEND_PORT` in `.env`.

**Docker build of the agent fails at "apt-get install adb"**
Some minimal base images/mirrors do not carry the Debian `adb` package. Install the agent natively on that host instead (`scripts/install-agent.sh`) — that is the recommended path for AVD hosts anyway.
