# Installation

## 1. Control plane + dashboard with Docker Compose

Requirements: Docker Engine 24+, Docker Compose v2, `git` (or download the repository zip).

> No Linux machine? You can run the control plane and dashboard inside **GitHub Codespaces** from a phone browser: see [CODESPACES.md](CODESPACES.md). Real virtual phones still need a Linux host with KVM.

```bash
cp .env.example .env
./scripts/gen-secrets.sh
```

Edit `.env`:

- `SECRET_KEY` — required in production (compose refuses to interpolate it when empty)
- `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` — used only on the very first start (users table empty); remove them afterwards
- `AGENT_TOKEN` — only needed if you run the optional containerised agent
- `CORS_ORIGINS` — set it to your dashboard origin (e.g. `https://phones.example.com`)

Then:

```bash
docker compose up -d --build
docker compose ps          # backend should become healthy
docker compose logs -f backend
```

| URL | What |
| --- | --- |
| http://localhost:3000 | Dashboard (login with the bootstrap admin) |
| http://localhost:8000/api/v1/health | Backend health |
| http://localhost:8000/api/docs | Swagger UI for the API |

Data (SQLite database) is kept in the Docker volume `cpf_data`. Back it up with `docker run --rm -v cloudphonefarm_cpf_data:/data -v $PWD:/backup alpine tar czf /backup/cpf-data.tgz -C /data .`.

### First-run checklist

1. Sign in → you land on **Devices** (empty).
2. **Hosts** → register an agent (see [HOST_AGENT.md](HOST_AGENT.md)).
3. **Devices** → create a device on that host, press Start.
4. **Team** → create accounts for colleagues (operator or viewer) instead of sharing the admin login.
5. Change the admin password: create a new admin user, sign in as them, delete the bootstrap user (self-deletion is blocked).

## 2. Local development (no Docker)

Requirements: Python 3.10–3.12, Node 18+ and npm.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e runtime -r backend/requirements-dev.txt

cd backend
ENVIRONMENT=development LOCAL_RUNTIME_ENABLED=true SECRET_KEY=dev-secret \
INITIAL_ADMIN_EMAIL=admin@local INITIAL_ADMIN_PASSWORD=adminpassword1 \
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api and WebSockets to :8000
```

Or simply `./scripts/dev.sh` (Linux/macOS) after setting `.env`.

### Frontend build with a separate API host

If the dashboard is hosted on a different origin than the API, build with `VITE_API_URL`:

```bash
cd frontend
VITE_API_URL=https://api.phones.example.com npm run build
```

and add the dashboard origin to `CORS_ORIGINS`. For Docker, set `VITE_API_URL` in `.env` — compose passes it as a build argument.

## Production notes

- **TLS**: terminate HTTPS with Caddy/Traefik/nginx in front of the dashboard container; WebSocket upgrade must be forwarded (the bundled nginx config already sets `Upgrade`/`Connection` for `/api/`).
- **Do not expose** port 8000 publicly unless you rely on the API from the outside; the dashboard proxy is enough.
- **Secrets**: rotate `SECRET_KEY` (invalidates all tokens) and per-host agent tokens if exposed. Use a different `AGENT_TOKEN` per host if your threat model needs it — the token is stored per host row.
- **Database**: SQLite is the default and is fine for a single control-plane instance. `DATABASE_URL` accepts any SQLAlchemy URL, but only SQLite is bundled/tested today (no Alembic migrations yet — a PostgreSQL driver and migrations are on the roadmap).
- **Backups**: the compose volume `cpf_data` holds everything (users, hosts, devices, runs, audit).
- **Upgrades**: `git pull && docker compose up -d --build`. Tables are created automatically on start; schema migrations are not yet automated.

## Uninstall

```bash
docker compose down -v     # -v also deletes the cpf_data volume (all state)
```
