# Security

## Reporting a vulnerability

Open a private security advisory on the GitHub repository (Security → Report a vulnerability) or contact the maintainer directly. Do not open a public issue for exploitable problems. Please include steps to reproduce and the affected version/commit.

## What CloudPhoneFarm protects, and how

| Concern | Control |
| --- | --- |
| Password storage | Argon2id via `argon2-cffi` (`app/security.py`). Plain passwords are never stored or logged. |
| Session tokens | HS256 JWT signed with `SECRET_KEY`, carrying user id, role and expiry (`ACCESS_TOKEN_EXPIRE_MINUTES`). In production the backend refuses to start without an explicit `SECRET_KEY`. Warnings are logged if an ephemeral development key is used. |
| Brute force | 8 failed logins per (email, client IP) within 300 s → HTTP 429 for that pair. Failed and successful logins are audited. |
| Authorisation | Three roles enforced by FastAPI dependencies on every route: `viewer` (read-only), `operator` (device/group/workflow operations), `admin` (hosts, users, audit). Inactive users are rejected at token validation. Last-active-admin protections on user update/delete. |
| Host authentication | Each host row stores a token the admin registered; the control plane sends it as `X-Agent-Token`. The agent compares tokens in constant time and rejects everything else with 401. |
| Command injection | Control input is validated: numeric ranges, package-name regex, text length caps. Shell commands must match an allowlist prefix and may not contain shell metacharacters. All subprocesses are executed with argument lists — never through a shell. Both backend and agent run the same validation code (`cpf_runtime/control.py`). |
| Secrets | Only in environment / git-ignored `.env`. Host tokens are write-only from the API's point of view (never returned by serializers). No default credentials are baked in; the bootstrap admin is opt-in via env vars and only created on an empty users table. |
| Transport | Put the dashboard behind HTTPS (Caddy/Traefik/nginx). WebSocket auth uses a query-string JWT because browsers cannot attach headers to WebSocket upgrades — keep access logs free of query strings or use short-lived tokens. |
| Headers | Backend sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`. CORS is restricted to `CORS_ORIGINS`. |
| Auditability | `audit_logs` records who did what, to which target, from which IP, with a JSON detail. Admin-only read API and dashboard page. |

## Deployment hardening checklist

- [ ] `ENVIRONMENT=production` with a unique `SECRET_KEY` (≥ 48 random bytes) and a strong unique bootstrap admin password; remove `INITIAL_ADMIN_*` from `.env` after first start.
- [ ] HTTPS termination in front of the dashboard; HTTP redirected.
- [ ] Backend port 8000 not published publicly (compose publishes it for convenience — remove the `ports` mapping on the backend service and use the frontend proxy if you don't need direct API access).
- [ ] Agent port 9100 (and Appium 4723) reachable only from the control plane (private network / VPN / security group).
- [ ] One `AGENT_TOKEN` per host process (best practice); rotate on suspicion. Note: the host token can only be replaced by re-registering the host in the current API.
- [ ] Regular backups of the `cpf_data` volume; treat backups as sensitive (they contain password hashes and host tokens).
- [ ] Review the **Audit** page periodically; create individual operator accounts instead of sharing the admin login.
- [ ] Keep the shell allowlist minimal for your use case.
- [ ] Pin and update base images (python:3.12-slim, node:20-alpine, nginx:1.27-alpine) and Python/npm dependencies.

## Known limitations (not yet addressed)

- No two-factor authentication or SSO/OIDC yet.
- No per-host token update endpoint (delete + re-register the host to change it).
- JWTs are stateless: deactivating a user blocks API calls immediately (user row is checked), but a stolen token stays cryptographically valid until expiry if the user is still active. Lower `ACCESS_TOKEN_EXPIRE_MINUTES` if that matters to you.
- SQLite has no row-level security; protect the data volume and host filesystem.
- Rate limiting exists for login only; other endpoints rely on the reverse proxy for abuse protection.
- No CSRF concerns in the default architecture: the dashboard sends the JWT via `Authorization` header from localStorage, not cookies. Do not move the token into cookies without adding CSRF protection.
- Workflow `shell` steps run with the same allowlist as interactive shell; verify exported values don't contain sensitive production data before sharing screenshots or run logs.

## Non-goals

CloudPhoneFarm is intended for testing and managing devices you own or are authorised to use. It does not implement, and pull requests adding, features for fake engagement, spam, ad fraud, or evading platform integrity controls will be declined.
