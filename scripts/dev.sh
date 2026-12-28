#!/usr/bin/env bash
# Local development: backend on :8000 (with autoreload) and Vite on :5173.
# Requires: python3 + pip deps from backend/requirements-dev.txt and npm.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Creating .env from .env.example"
  cp "$ROOT/.env.example" "$ROOT/.env"
  echo "NOTE: set SECRET_KEY / INITIAL_ADMIN_* in .env."
fi

echo "Installing runtime + backend (editable)…"
python3 -m pip install -e "$ROOT/runtime" -r "$ROOT/backend/requirements-dev.txt"

( cd "$ROOT/backend" && cp -n "$ROOT/.env" .env 2>/dev/null || true; ENVIRONMENT=development LOCAL_RUNTIME_ENABLED=true uvicorn app.main:app --reload --port 8000 ) &
BACK_PID=$!
trap 'kill $BACK_PID 2>/dev/null || true' EXIT

cd "$ROOT/frontend"
npm install
npm run dev
