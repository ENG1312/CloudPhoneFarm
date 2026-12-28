#!/usr/bin/env bash
# Runs on every Codespace start/resume: bring the stack back up.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ] && [ "${CODESPACES:-}" = "true" ]; then
  docker compose up -d
fi
