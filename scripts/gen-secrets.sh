#!/usr/bin/env bash
# Prints fresh random values for .env (SECRET_KEY, AGENT_TOKEN, admin password).
set -euo pipefail
command -v openssl >/dev/null || { echo "openssl is required" >&2; exit 1; }
echo "SECRET_KEY=$(openssl rand -hex 48)"
echo "AGENT_TOKEN=$(openssl rand -hex 32)"
echo "INITIAL_ADMIN_PASSWORD=$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)"
