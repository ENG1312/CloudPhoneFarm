#!/usr/bin/env bash
# Native install of the CloudPhoneFarm host agent on a Linux emulator host.
#
#   sudo ./scripts/install-agent.sh            # installs /opt/cloudphonefarm + systemd unit
#   sudo ./scripts/install-agent.sh --no-systemd
#
# Requirements: python3 (>=3.10) with venv, adb on PATH, and for AVDs the
# Android SDK emulator + avdmanager on PATH (see docs/HOST_AGENT.md).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${CPF_PREFIX:-/opt/cloudphonefarm}"
SERVICE_USER="${CPF_USER:-cpf}"
WITH_SYSTEMD="yes"
[[ "${1:-}" == "--no-systemd" ]] && WITH_SYSTEMD="no"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root (sudo), or set CPF_PREFIX to a writable directory and run with --no-systemd." >&2
  exit 1
fi

echo "==> Checking prerequisites"
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 1; }
command -v adb >/dev/null || echo "WARN: adb not on PATH — install Android platform-tools before starting devices"
if [[ ! -e /dev/kvm ]]; then
  echo "WARN: /dev/kvm missing. AVDs will be painfully slow or fail. Enable VT-x/AMD-V in the BIOS and load kvm_intel/kvm_amd."
fi

echo "==> Creating service user and directories"
id -u "$SERVICE_USER" >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
mkdir -p "$PREFIX" /tmp/cpf-logs

echo "==> Copying runtime + agent"
rm -rf "$PREFIX/runtime" "$PREFIX/agent"
cp -r "$REPO_DIR/runtime" "$PREFIX/runtime"
cp -r "$REPO_DIR/agent" "$PREFIX/agent"
find "$PREFIX" -name '__pycache__' -type d -prune -exec rm -rf {} +

echo "==> Installing Python dependencies in a virtualenv"
python3 -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install --upgrade pip >/dev/null
"$PREFIX/venv/bin/pip" install "$PREFIX/runtime" -r "$PREFIX/agent/requirements.txt"

if [[ -f "$PREFIX/agent.env" ]]; then
  echo "==> Keeping existing $PREFIX/agent.env"
else
  echo "==> Writing $PREFIX/agent.env (edit paths if needed)"
  cat > "$PREFIX/agent.env" <<EOF
# Shared secret — must match the token you register the host with in the dashboard.
AGENT_TOKEN=change-me-replaced-on-install
AGENT_APPIUM_URL=
ADB_PATH=adb
EMULATOR_PATH=emulator
AVDMANAGER_PATH=avdmanager
DOCKER_PATH=docker
AGENT_LOG_DIR=/tmp/cpf-logs
ADB_SHELL_ALLOWLIST=getprop,dumpsys,pm list,pm path,settings get,wm,am start,am force-stop,input,ls
EOF
  sed -i "s/^AGENT_TOKEN=change-me-.*/AGENT_TOKEN=$(openssl rand -hex 32)/" "$PREFIX/agent.env"
fi
chown -R "$SERVICE_USER:$SERVICE_USER" "$PREFIX" /tmp/cpf-logs
chmod 600 "$PREFIX/agent.env"

if [[ "$WITH_SYSTEMD" == "yes" && -d /etc/systemd/system ]]; then
  echo "==> Installing systemd unit cpf-agent.service"
  cat > /etc/systemd/system/cpf-agent.service <<EOF
[Unit]
Description=CloudPhoneFarm Host Agent
After=network-online.target docker.service
Wants=network-online.target

[Service]
User=$SERVICE_USER
WorkingDirectory=$PREFIX/agent
EnvironmentFile=$PREFIX/agent.env
ExecStart=$PREFIX/venv/bin/uvicorn cpf_agent.main:app --host 0.0.0.0 --port 9100
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable cpf-agent.service
  echo "Start it with: sudo systemctl start cpf-agent && sudo systemctl status cpf-agent"
else
  echo "Run manually:"
  echo "  set -a; . $PREFIX/agent.env; set +a"
  echo "  cd $PREFIX/agent && $PREFIX/venv/bin/uvicorn cpf_agent.main:app --host 0.0.0.0 --port 9100"
fi

echo
echo "Agent token (register the host with this value):"
grep '^AGENT_TOKEN=' "$PREFIX/agent.env" | cut -d= -f2
