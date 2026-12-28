# Contributing

Thanks for helping! Issues and pull requests are welcome.

## Development setup

```bash
# backend + runtime
python3 -m venv .venv && . .venv/bin/activate
pip install -e runtime -r backend/requirements-dev.txt

# frontend
cd frontend && npm install
```

Run the stack locally with `./scripts/dev.sh` (or Docker: `docker compose up --build`).

## Before opening a PR

1. `cd backend && python -m pytest -q tests` passes.
2. `cd frontend && npm run build` passes (TypeScript strict build).
3. `python -m compileall -q backend/app agent/cpf_agent runtime/cpf_runtime` is clean.
4. No secrets, tokens, real customer data or device dumps in the diff.
5. Behaviour changes are reflected in docs/ (README, API.md, IMPLEMENTED_VS_PLANNED.md).

CI runs the same checks on every push and pull request.

## Code map

- `runtime/cpf_runtime/` — shared ADB/AVD/Redroid/control/metrics primitives. No third-party dependencies; keep it pure Python so both backend and agent can install it everywhere.
- `backend/app/routers/` — thin HTTP layer (auth, validation via Pydantic schemas, audit, publish events). Business logic lives in `services/`.
- `backend/app/services/devices.py` — lifecycle; `poller.py` — real-state reconciliation loops; `engine.py` — automation runner; `scheduler.py` — cron; `hosts.py` — local and HTTP host adapters.
- `agent/cpf_agent/main.py` — host agent endpoints. Any new device operation must exist here (and in the local adapter) and be validated in `cpf_runtime`.
- `frontend/src/` — pages in `pages/`, primitives in `components/ui.tsx`, typed API client in `lib/api.ts` (mirror any API change in `lib/types.ts`).

## Design rules

- **Never fake device state.** Status transitions come from ADB/Android evidence. If a capability is stubbed, it must return an explicit error, not a pretend success.
- **Validate twice.** New control actions must be validated on the backend and re-validated in the shared runtime used by the agent.
- **Keep audit coverage.** New mutating operations should call `record_audit` and publish an event.
- **Migrations.** Schema changes require a note in the PR description; automated migrations (Alembic) are not set up yet, so prefer additive, backward-compatible changes.
- **Security.** No secrets in code, no shell=True, no dynamic `eval`, parameterised queries via SQLAlchemy only.

## Commit & PR style

Conventional-style subjects (`feat: add swipe duration clamp`, `fix: agent returns 409 for unknown serial`), small focused PRs, description with what/why/how-tested. Screenshots of UI changes are appreciated.

## Ideas that fit the roadmap

See [docs/IMPLEMENTED_VS_PLANNED.md](IMPLEMENTED_VS_PLANNED.md) — pick anything from the planned list and say so in an issue first for larger work.
