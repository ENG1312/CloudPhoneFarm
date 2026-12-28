#!/usr/bin/env bash
# One-time setup inside a GitHub Codespace (runs automatically on creation).
# Creates .env with fresh random secrets and starts the stack.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  secret="$(openssl rand -hex 48)"
  token="$(openssl rand -hex 32)"
  password="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-16)"
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${secret}|" .env
  sed -i "s|^AGENT_TOKEN=.*|AGENT_TOKEN=${token}|" .env
  sed -i "s|^INITIAL_ADMIN_EMAIL=.*|INITIAL_ADMIN_EMAIL=admin@example.com|" .env
  sed -i "s|^INITIAL_ADMIN_PASSWORD=.*|INITIAL_ADMIN_PASSWORD=${password}|" .env
  {
    echo "CloudPhoneFarm - dashboard login for this Codespace"
    echo "Email:    admin@example.com"
    echo "Password: ${password}"
    echo ""
    echo "Change the password after the first login. This file is outside the"
    echo "repository and is not committed anywhere."
  } > "$HOME/cpf-login.txt"
fi

echo "----------------------------------------------------------------------"
echo " CloudPhoneFarm is starting. Dashboard: open the 'Ports' tab and click"
echo " the forwarded address for port 3000 (or the browser tab that opens)."
echo " Admin login is saved in $HOME/cpf-login.txt"
echo "----------------------------------------------------------------------"
docker compose up -d --build
docker compose ps
