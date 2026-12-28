# CloudPhoneFarm

**Self-hosted, cloud-ready management platform for a farm of virtual Android devices (AVD, Redroid, or any ADB-reachable device).**

CloudPhoneFarm gives you one web dashboard (browser only — nothing to install on your phone) to create, boot, watch and control virtual Android phones that run on your own Linux machines. Built for QA and test automation teams: React + TypeScript dashboard, Python + FastAPI control plane, a lightweight host agent on every emulator machine, WebSocket live events and live screen streaming, Docker Compose deployment, JWT auth with RBAC and a full audit log.

> **Honest by design.** The control plane never fakes device state. A device is shown as _running_ only after ADB reports it online **and** Android confirms _sys.boot_completed = 1_. Anything listed as _planned_ below is not implemented yet.

---

## Features

### Implemented

| Area | What you get |
| --- | --- |
| **Auth & RBAC** | JWT (HS256) login, Argon2 password hashing, roles **admin / operator / viewer**, login lockout after repeated failures, bootstrap admin on first start, no hardcoded secrets |
| **Devices** | Create, start, stop, restart, delete virtual devices per host. Engines: **AVD** (Android SDK emulator), **Redroid** (Android in Docker), **external** (import an ADB device you already run — observe/control only) |
| **Real state reconciliation** | Background loops poll the host agent / ADB and reconcile status: _starting_ → _running_ only after Android boot completes; errors surfaced with the real message |
| **Live screen (browser)** | WebSocket stream of PNG frames (about every 0.8 s) from _adb exec-out screencap_, plus one-shot screenshots |
| **Remote control** | Tap, swipe, text input, key events (back/home/recents/enter), open/close app, allow-listed shell commands — validated again on the host side |
| **Metrics** | CPU %, memory, storage and battery sampled over ADB, stored with retention, latest values and history per device |
| **Groups** | Named device groups (e.g. _Group 01 · Devices 1–10_) with start / stop / restart for the whole group and one-click workflow runs |
| **Automations** | Workflow builder (up to 200 steps), 12 action types incl. Appium/UiAutomator2 UI steps, per-step retries, manual run on devices or a group, cron schedules (UTC), parallel execution with a concurrency cap, run history with live log, cancellation |
| **Hosts** | Register agent hosts with shared token, health check, ADB device discovery and import, optional Appium URL per host |
| **Audit log** | Every login, control command, device action, automation and admin change recorded with user, IP and detail |
| **Live events** | WebSocket event bus (_device.updated_, _host.updated_, _run.updated_, …) that keeps every open dashboard in sync |
| **Ops** | Docker Compose stack, Dockerfiles for backend/frontend/agent, .env template, Makefile, install scripts, GitHub Actions CI, pytest suite |

### Planned (not implemented yet)

See [docs/IMPLEMENTED_VS_PLANNED.md](docs/IMPLEMENTED_VS_PLANNED.md) for the exact, kept-up-to-date split.

- Drag-and-drop workflow designer, conditional branches, data-driven test sets
- Appium session pooling, APK library / upload UI, logcat streaming
- PostgreSQL migrations (Alembic), Redis event bus, horizontal control plane
- Per-tenant isolation, OIDC/SSO, 2FA
- Object storage for screenshots and run artifacts, Grafana dashboard
- Kubernetes/Helm chart, autoscaling of emulator hosts

---

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React dashboard] -->|HTTPS /api + WS| N[nginx<br/>frontend container]
    N --> B[FastAPI control plane<br/>JWT, RBAC, scheduler, automation engine]
    B --> DB[(SQLite / PostgreSQL)]
    B -->|HTTP + X-Agent-Token| A1[Host agent<br/>Linux + KVM + Android SDK]
    B -->|HTTP + X-Agent-Token| A2[Host agent<br/>Linux + Docker (Redroid)]
    A1 --> E1[AVD emulators<br/>emulator-5554 …]
    A2 --> E2[Redroid containers<br/>127.0.0.1:5555 …]
    style U fill:#1e293b,stroke:#94a3b8,color:#e2e8f0
    style B fill:#0b3b5c,stroke:#38bdf8,color:#e2e8f0
    style DB fill:#1e293b,stroke:#94a3b8,color:#e2e8f0
```

- **Control plane** (`backend/`) — API, RBAC, scheduler, automation engine, polling loops. Pure controller; in the default stack it runs no emulator itself (`LOCAL_RUNTIME_ENABLED=false`).
- **Host agent** (`agent/`) — installed on each Linux emulator machine. Owns the ADB / emulator / Docker calls and exposes a small token-protected HTTP API. Hosts are never exposed inbound from the internet: the control plane calls them over your private network or VPN.
- **Shared runtime** (`runtime/cpf_runtime/`) — one pure-Python package for ADB, AVD/Redroid drivers, control validation and metrics, used by both backend and agent so rules cannot drift apart.
- **Dashboard** (`frontend/`) — dark, responsive React/Vite app. nginx serves it and proxies `/api/` (including WebSockets) to the backend.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Quick start (control plane + dashboard)

Prerequisites on the machine that runs the control plane: **Docker Engine + Docker Compose v2** (any small Linux VM or server; 2 vCPU / 2 GB RAM is enough — the emulators run elsewhere).

```bash
git clone https://github.com/<your-account>/CloudPhoneFarm.git
cd CloudPhoneFarm

cp .env.example .env
./scripts/gen-secrets.sh          # prints fresh SECRET_KEY / AGENT_TOKEN / admin password
# edit .env: set SECRET_KEY, INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD, AGENT_TOKEN

docker compose up -d --build
```

- Dashboard: <http://localhost:3000> — sign in with the `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` you put in `.env`.
- API docs (Swagger): <http://localhost:8000/api/docs>
- Health: <http://localhost:8000/api/v1/health>

Change the ports with `FRONTEND_PORT` / `BACKEND_PORT`. For internet-facing deployments put TLS in front (Caddy, Traefik, nginx) — see [docs/INSTALL.md](docs/INSTALL.md#production-notes).

### No Linux machine? Run the control plane in GitHub Codespaces (works from a phone browser)

GitHub Codespaces gives you a temporary Linux container with Docker, free for personal accounts within the monthly quota. Nothing to install on your side: the dashboard opens as a normal HTTPS web page in your phone browser.

1. On GitHub (mobile browser): **Code → Codespaces → Create codespace on main**.
2. Wait a few minutes for setup. The dev container creates `.env` with random secrets, builds and starts the stack, and prints the login file.
3. Open the forwarded address for port **3000** (`https://<codespace-name>-3000.app.github.dev`), also listed under the **Ports** tab. That is the dashboard.
4. The admin email is `admin@example.com`; the generated password is in the Codespace terminal: `cat ~/cpf-login.txt`.
5. Idle Codespaces stop by themselves; when you reopen it the stack starts again automatically.

**What Codespaces cannot do:** run the virtual phones. A Codespace has no `/dev/kvm` and no privileged kernel access, so neither the Android emulator nor Redroid can boot there. The dashboard works fully (users, groups, workflows, audit), but devices need a host agent running on a Linux machine with KVM. Step-by-step: [docs/CODESPACES.md](docs/CODESPACES.md).

---

## Add a virtual phone (emulator host)

You need a Linux machine with hardware virtualisation (KVM). That can be the same machine if it is a Linux host with `/dev/kvm`, or any other Linux box/VPS with nested virtualisation.

**AVD host (Android SDK emulator) — recommended**

```bash
# 1. On the emulator host, as the user that will run the agent:
./scripts/setup-android-sdk.sh ~/android-sdk     # cmdline-tools, platform-tools, emulator, Android 34 image

# 2. Make the SDK paths visible to the agent in agent.env, then install the agent (systemd):
sudo ./scripts/install-agent.sh
sudo nano /opt/cloudphonefarm/agent.env          # EMULATOR_PATH, AVDMANAGER_PATH, ADB_PATH, AGENT_APPIUM_URL
sudo systemctl start cpf-agent                   # listens on :9100
```

**Redroid host (Android in Docker)**

`Docker` + `binder_linux` / `ashmem` kernel modules on the host, then either install the agent natively or run the containerised agent: `docker compose --profile agent up -d agent`.

**Then, in the dashboard**

1. Sign in as admin → **Hosts** → **+ Register host**: name, agent URL (`http://<host-ip>:9100`), the `AGENT_TOKEN` from `/opt/cloudphonefarm/agent.env`, optional Appium URL. The backend performs a health check immediately.
2. **Devices** → **+ New device**: choose the host, engine (`avd`, `redroid` or `external`), name it, optionally set cores/RAM.
3. Press **Start**. Status stays _starting_ until ADB reports the device and Android reports boot completed; then it becomes _running_.
4. Open the device → live screen stream, tap/swipe/text/keypad controls, shell console, metrics and its run history.

Detailed host guide (systemd, Appium, Redroid, tokens, firewall): [docs/HOST_AGENT.md](docs/HOST_AGENT.md).

---

## Repository layout

```
cloudphonefarm/
├── backend/                 FastAPI control plane
│   ├── app/
│   │   ├── main.py          app factory, lifespan loops, bootstrap admin
│   │   ├── config.py        pydantic-settings configuration
│   │   ├── models.py        SQLAlchemy models (users, hosts, devices, groups, workflows, runs, metrics, audit)
│   │   ├── schemas.py       Pydantic API contract
│   │   ├── workflow_spec.py declarative automation step validation
│   │   ├── routers/         auth, users, hosts, devices, groups, workflows, dashboard, audit, ws
│   │   └── services/        hosts adapters, device lifecycle, poller, engine, scheduler, appium, audit
│   ├── tests/               pytest suite (spec, control allowlist, metrics parsers, API)
│   ├── requirements*.txt
│   └── Dockerfile
├── runtime/cpf_runtime/     shared ADB client, AVD/Redroid drivers, control, metrics
├── agent/cpf_agent/         host agent (token-protected HTTP service)
│   └── Dockerfile
├── frontend/                React 18 + TypeScript + Vite dashboard
│   ├── src/pages/           Login, Dashboard (devices + create), Device detail, Groups, Automations, Hosts, Team, Audit
│   ├── src/components/      UI primitives, device thumbnail, live screen stream
│   └── nginx.conf, Dockerfile
├── docs/                    INSTALL, HOST_AGENT, API, ARCHITECTURE, TROUBLESHOOTING, IMPLEMENTED_VS_PLANNED, SECURITY
├── scripts/                 setup-android-sdk.sh, install-agent.sh, gen-secrets.sh, dev.sh
├── docker-compose.yml, Makefile, .env.example, LICENSE (MIT), .github/workflows/ci.yml
```

---

## Configuration

All settings are environment variables; _.env.example_ documents every one. The important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `production` refuses to start without a real `SECRET_KEY` |
| `SECRET_KEY` | — | JWT signing key, `openssl rand -hex 48` |
| `DATABASE_URL` | `sqlite:///./data/cpf.db` (compose: `sqlite:////data/cpf.db`) | Any SQLAlchemy URL; PostgreSQL driver is not bundled yet |
| `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` | — | Admin created only while the users table is empty |
| `LOCAL_RUNTIME_ENABLED` | `true` (compose: `false`) | Allow the backend to run emulators on its own machine |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | JWT lifetime |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Comma-separated allowed origins |
| `MAX_PARALLEL_TASKS` | `8` | Concurrency cap for automation runs |
| `ADB_SHELL_ALLOWLIST` | common read-only prefixes | Comma-separated command prefixes allowed through the shell channel |
| `AGENT_TOKEN` | — | Shared secret between control plane and host agent (agent side; register the same value per host) |
| `VITE_API_URL` | empty | Leave empty to use the bundled nginx proxy; set to an absolute API URL for split hosting |

---

## Testing

```bash
# Backend (unit + API tests; uses an isolated temporary SQLite DB)
python -m pip install ./runtime -r backend/requirements-dev.txt
cd backend && python -m pytest -q tests

# Frontend type-check & production build
cd frontend && npm install && npm run build
```

CI runs exactly these jobs on every push and pull request ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

---

## Security notes

- Passwords are hashed with Argon2id; JWTs are signed with `SECRET_KEY` (HS256) and expire.
- Roles: **viewer** (read-only), **operator** (devices, groups, automations), **admin** (also hosts, users, audit).
- Control commands are structured and validated on the backend **and** on the host agent; shell commands must match the configured allowlist and may not contain shell metacharacters.
- Host agents require `X-Agent-Token` on every call; keep them on a private network/VPN and never publish port 9100 to the internet.
- No default passwords, no secrets in the repository (`.env` is git-ignored). Rotate `SECRET_KEY` / `AGENT_TOKEN` if they leak.

See [docs/SECURITY.md](docs/SECURITY.md).

## Intended use

CloudPhoneFarm is for legitimate QA, app testing and automation of devices **you own or are authorised to use**. It deliberately offers no features for fake engagement, spam, ad fraud or evading platform controls.

## License

MIT — see [LICENSE](LICENSE).
