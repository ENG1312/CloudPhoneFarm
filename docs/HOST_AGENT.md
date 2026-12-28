# Host agent — running virtual phones on your own Linux machines

The **host agent** (`agent/cpf_agent/`) is a small FastAPI service that runs on every machine that actually hosts Android instances. The control plane never talks to ADB, Docker or the emulator directly: it calls the agent over HTTP with a shared token (`X-Agent-Token` header), and the agent performs the real work through `adb`, the Android SDK emulator, or Docker.

```
 control plane  ──HTTP + X-Agent-Token──▶  host agent :9100  ──▶  adb / emulator / docker
```

## Requirements per host

| Engine | Needs on the host |
| --- | --- |
| **AVD** (`engine=avd`) | Linux with KVM (`/dev/kvm`), Android SDK cmdline-tools, platform-tools (`adb`), emulator, and at least one x86_64 system image |
| **Redroid** (`engine=redroid`) | Linux + Docker, binder/ashmem kernel modules (use a Redroid-capable kernel), image `redroid/redroid:11.0.0-latest` |
| **External** (`engine=external`) | Any ADB-visible device or emulator you booted yourself. Attached for observation and control; power actions (start/stop/restart) are rejected |

Recommended host size: 4 vCPU / 8 GB RAM for 2–3 AVDs (each AVD uses ~2 GB). Give each device its own `cpu_cores` / `memory_mb` when you create it.

## 1. AVD host — step by step

### 1.1 Prepare Android SDK

```bash
# as the user that will run the agent (not root)
./scripts/setup-android-sdk.sh ~/android-sdk
```

The script downloads Android command-line tools, installs `platform-tools`, `emulator` and the `system-images;android-34;google_apis;x86_64` image, accepts licences and creates a sample AVD (`cpf_base`). Check KVM: `ls -l /dev/kvm` must exist, and the agent user must be able to use it (`sudo usermod -aG kvm <user>`, then re-login).

### 1.2 Install the agent (native, systemd)

```bash
sudo ./scripts/install-agent.sh
sudo nano /opt/cloudphonefarm/agent.env
```

Set at least:

```ini
EMULATOR_PATH=/home/<agent-user>/android-sdk/emulator/emulator
AVDMANAGER_PATH=/home/<agent-user>/android-sdk/cmdline-tools/latest/bin/avdmanager
ADB_PATH=/home/<agent-user>/android-sdk/platform-tools/adb
AGENT_TOKEN=<token printed by the installer>
```

Then:

```bash
sudo systemctl start cpf-agent
sudo systemctl status cpf-agent
sudo journalctl -u cpf-agent -f
curl -H "X-Agent-Token: <AGENT_TOKEN>" http://127.0.0.1:9100/api/v1/health
```

The health response tells you what the agent can see on that machine:

```json
{"ok": true, "hostname": "emu-01", "cpu_count": 8, "adb_available": true,
 "emulator_available": true, "docker_available": false, "appium_url": null, "version": "0.1.0"}
```

### 1.3 Register the host in the dashboard

Admin account → **Hosts** → **+ Register host**:

- **Host name**: e.g. `emu-host-01`
- **Agent base URL**: `http://<host-ip>:9100` (must be reachable from the backend container/host)
- **Agent token**: the same `AGENT_TOKEN` as in `/opt/cloudphonefarm/agent.env`
- **Appium URL** (optional): `http://<host-ip>:4723` if you run Appium there

The backend performs a health check on registration. Use **Check** to re-probe and **Discover** to list ADB devices currently visible on that host; from there you can attach an unmanaged device as an _external_ device.

### 1.4 Create and start a device

**Devices** → **+ New device**:

| Field | Notes |
| --- | --- |
| Name | Free text, shown in the dashboard |
| Host | The agent host registered above |
| Engine | `avd` for Android SDK emulators |
| Android version | Optional label; AVD uses the image from `system_image` |
| CPU cores / memory MB | Optional limits passed to the emulator when supported |

Optional advanced JSON in the create dialog:

```json
{
  "avd_name": "cpf_dev_001",
  "system_image": "system-images;android-34;google_apis;x86_64",
  "device_profile": "pixel_6",
  "app_package": "com.example.app"
}
```

What happens on **Start** (all of it real, none simulated):

1. The control plane allocates a free even console port in 5554–5680 and asks the host agent to provision (create the AVD definition if needed).
2. The agent launches the emulator headless with `-no-window -no-audio -no-snapshot -gpu swiftshader_indirect -no-boot-anim` and waits for ADB to see `emulator-<port>`.
3. The backend state loop polls the agent. The device goes `starting` → `running` only when `adb get-state = device` **and** `getprop sys.boot_completed = 1`. On timeout (`BOOT_TIMEOUT_SECONDS`, default 180 s) it is marked `error` with the real reason.
4. **Stop** kills the emulator through `adb emu kill` (with a timeout); **Restart** = stop + start; **Delete** stops it and removes the device and its AVD definition.

## 2. Redroid host (Android in Docker)

1. Prepare a host with Docker and a kernel that provides Android binder/ashmem (many cloud providers offer images with `binder_linux`; follow Redroid's own documentation for your kernel and load the modules before starting containers).
2. Install the agent natively as above (set `DOCKER_PATH=docker`) **or** run the containerised agent on that host:

```bash
docker compose --profile agent up -d agent   # network_mode: host, mounts /var/run/docker.sock and /dev/kvm
```

3. Create a device with **engine = Redroid** on that host. The agent runs the image (default `redroid/redroid:11.0.0-latest`) bound to the allocated port, connects ADB to `127.0.0.1:<port>` and the same boot verification applies. Optional config JSON: `{ "image": "redroid/redroid:12.0.0-latest", "container_name": "my-dev" }`.

Redroid requires the container to run privileged with binder mounts; that is done inside the agent's RedroidDriver, not by the control plane.

## 3. Appium / UiAutomator2

Workflow steps `appium_click`, `appium_type` and `appium_assert_text` use a W3C WebDriver session against **Appium 2 with the UiAutomator2 driver** running on the same host as the device:

```bash
npm install -g appium
appium driver install uiautomator2
appium --address 0.0.0.0 --port 4723
```

Set `AGENT_APPIUM_URL=http://<host-ip>:4723` in `agent.env` (so the health check advertises it) and/or set the **Appium URL** on the host row in the dashboard. The automation engine creates one session per run on `appium:udid = device serial` and quits it at the end. If no Appium URL is configured, Appium steps fail with a clear error — nothing is simulated.

## 4. Agent API (for reference)

Every route requires the header `X-Agent-Token: <AGENT_TOKEN>` (constant-time compared). Base path `/api/v1`.

| Method & path | Purpose |
| --- | --- |
| `GET /health` | Hostname, CPU count, adb/emulator/docker availability, appium url |
| `GET /devices` | `adb devices -l` parsed |
| `POST /provision` | Create AVD definition / prepare Redroid / validate external serial |
| `GET /devices/{serial}/state` | ADB state, boot_completed, android version, resolution |
| `POST /devices/{serial}/start · /stop · /remove · /connect` | Power and lifecycle |
| `GET /devices/{serial}/metrics` | CPU, memory, storage, battery via ADB |
| `GET /devices/{serial}/screenshot` | PNG via `adb exec-out screencap -p` |
| `POST /devices/{serial}/control` | Structured control command (tap, swipe, text, key, open_app, close_app, shell) |
| `POST /devices/{serial}/shell` | Allow-listed ADB shell command |

## 5. Networking & security

- Put agents on a private network or VPN together with the control plane. Only the backend needs to reach port **9100** (and **4723** for Appium). Never publish 9100 to the internet; if you must cross untrusted networks, put TLS (Caddy/nginx) in front of the agent.
- `AGENT_TOKEN` is a shared secret per agent process; the control plane stores the token per host row. To rotate: generate a new token, update `agent.env`, restart the agent, then delete and re-register the host in the dashboard (the API does not yet expose token update in place).
- The agent applies the same allowlist as the backend for `shell` commands (`ADB_SHELL_ALLOWLIST` env on the agent, default: getprop, dumpsys, pm list, pm path, settings get, wm, am start, am force-stop, input, ls) and rejects shell metacharacters.

## 6. Uninstall the agent

```bash
sudo systemctl disable --now cpf-agent
sudo rm /etc/systemd/system/cpf-agent.service && sudo systemctl daemon-reload
sudo rm -rf /opt/cloudphonefarm
```
