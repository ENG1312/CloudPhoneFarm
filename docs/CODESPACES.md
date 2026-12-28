# Running CloudPhoneFarm from a phone with GitHub Codespaces

This guide is for people who have **no Linux machine** — only a phone and a
GitHub account. GitHub Codespaces gives you a temporary Linux container in the
cloud with Docker inside, and the dashboard is a normal HTTPS web page you open
in the phone browser.

## What you get, and what you do not

| | In a Codespace |
| --- | --- |
| Dashboard (React UI) | Yes — forwarded HTTPS URL on port 3000 |
| API + Swagger docs | Yes — port 8000 (also proxied by the dashboard on /api) |
| Users, hosts registry, groups, workflows, audit log | Yes |
| Real virtual Android phones (AVD emulator, Redroid) | **No** — see below |

A Codespace VM has no `/dev/kvm`, no privileged containers and no kernel
module loading. The Android SDK emulator needs hardware virtualisation, and
Redroid needs `binder_linux` on the host kernel. So devices cannot boot inside
a Codespace, and this project does not pretend otherwise: without a reachable
host agent the device list simply stays empty / shows hosts as unreachable.

To get actual virtual phones you still need one Linux machine with KVM that
runs the host agent (`scripts/install-agent.sh`, see
[HOST_AGENT.md](HOST_AGENT.md)): a cheap VPS with nested virtualisation, a
spare PC, or a machine of a friend or at work. The dashboard in the Codespace
then controls it from your phone over the public internet, exactly as it would
from a laptop.

## Step by step (phone only)

1. Open the repository in the mobile browser and sign in to GitHub:
   <https://github.com/ENG1312/CloudPhoneFarm>
2. Tap **Code → Codespaces → Create codespace on main**. (If GitHub asks to
   confirm the machine type, keep the default 2-core machine.)
3. Wait for the dev container to finish. On creation it runs
   `scripts/codespace-init.sh`, which:
   - copies `.env.example` to `.env` and fills it with random
     `SECRET_KEY`, `AGENT_TOKEN` and an admin password;
   - writes the login to `~/cpf-login.txt`;
   - runs `docker compose up -d --build` (the first build takes a few minutes).
4. When the **Ports** tab appears, open the forwarded address of port **3000**
   (`https://<codespace-name>-3000.app.github.dev`). If the browser does not
   open it automatically, tap the link in the Ports tab.
5. Log in with `admin@example.com` and the password shown by
   `cat ~/cpf-login.txt` in the Codespace terminal. Change it afterwards in
   **Users**.

## Coming back later

- Codespaces stop after a period of inactivity. Open
  <https://github.com/codespaces>, open the CloudPhoneFarm codespace, and wait
  a moment: `postStartCommand` runs `scripts/codespace-start.sh`, which brings
  the stack up again with the same database volume (`cpf_data`) and the same
  login.
- The Codespace is private to your GitHub account. Its forwarded URL requires
  your GitHub session, so other people cannot open your dashboard.
- Free quotas (as of 2026): personal accounts include a monthly allowance of
  Codespaces core-hours and storage (120 core-hours ≈ 60 hours on a 2-core
  machine). Check GitHub → Settings → Billing for your current usage. If the
  quota runs out, the codespace simply stops until the next month.

## Things to know

- The database lives in the Codespace's Docker volume. **Rebuilding the
  codespace from scratch deletes it.** For anything serious run the stack on a
  real machine with a persistent disk — but note that the Codespace is fine for
  evaluating the dashboard and for managing hosts once you have one.
- Secrets are generated locally inside the Codespace and never committed:
  `.env` is in `.gitignore`, and `~/cpf-login.txt` is outside the repository.
- The dev container only changes how the stack is launched. The image builds
  are the same `backend/Dockerfile` and `frontend/Dockerfile` used everywhere
  else.
- If the browser shows the dashboard but the login fails, the backend may still
  be starting: `docker compose ps` should show `backend` as healthy (it waits
  for the database and the bootstrap admin). Logs: `docker compose logs backend`.

## Files that make this work

- `.devcontainer/devcontainer.json` — machine image, Docker-in-Docker feature,
  forwarded ports 3000/8000, create/start hooks.
- `scripts/codespace-init.sh` — one-time `.env` generation and first build.
- `scripts/codespace-start.sh` — re-starts the stack when the Codespace resumes.
