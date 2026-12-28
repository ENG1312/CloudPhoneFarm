#!/usr/bin/env bash
# Installs the Android command-line tools, emulator and one system image for a
# headless AVD host. Run as the user that will own the agent (NOT root).
#
#   ./scripts/setup-android-sdk.sh [install_dir]
#
# Afterwards add to agent.env:
#   EMULATOR_PATH=<install_dir>/emulator/emulator
#   AVDMANAGER_PATH=<install_dir>/cmdline-tools/latest/bin/avdmanager
#   ADB_PATH=<install_dir>/platform-tools/adb
set -euo pipefail

SDK_DIR="${1:-$HOME/android-sdk}"
CMDLINE_ZIP_URL="https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
SYSTEM_IMAGE="system-images;android-34;google_apis;x86_64"
AVD_DEVICE="pixel_6"

mkdir -p "$SDK_DIR/cmdline-tools"
cd "$SDK_DIR"

if [[ ! -x cmdline-tools/latest/bin/sdkmanager ]]; then
  echo "==> Downloading Android command-line tools"
  curl -fsSL -o cmdline-tools.zip "$CMDLINE_ZIP_URL"
  unzip -q -o cmdline-tools.zip -d cmdline-tools
  rm -rf cmdline-tools/latest
  mv cmdline-tools/cmdline-tools cmdline-tools/latest
  rm -f cmdline-tools.zip
fi

export ANDROID_SDK_ROOT="$SDK_DIR"
export PATH="$SDK_DIR/cmdline-tools/latest/bin:$SDK_DIR/platform-tools:$SDK_DIR/emulator:$PATH"

echo "==> Accepting licenses and installing packages"
yes | sdkmanager --sdk_root="$SDK_DIR" --licenses >/dev/null
sdkmanager --sdk_root="$SDK_DIR" "platform-tools" "emulator" "$SYSTEM_IMAGE"

echo "==> Creating a base AVD 'cpf_base' (optional smoke test)"
if ! avdmanager list avd | grep -q "Name: cpf_base"; then
  echo no | avdmanager create avd -n cpf_base -k "$SYSTEM_IMAGE" -d "$AVD_DEVICE" --force
fi

echo "==> Checking KVM"
if [[ -e /dev/kvm ]]; then
  ls -l /dev/kvm
  echo "KVM OK. Make sure the agent user is in the 'kvm' group: sudo usermod -aG kvm $USER"
else
  echo "WARN: /dev/kvm not present — enable virtualisation in BIOS and load kvm_intel/kvm_amd."
fi

cat <<EOF

Android SDK ready at $SDK_DIR
Use these values in agent.env:
  EMULATOR_PATH=$SDK_DIR/emulator/emulator
  AVDMANAGER_PATH=$SDK_DIR/cmdline-tools/latest/bin/avdmanager
  ADB_PATH=$SDK_DIR/platform-tools/adb
EOF
