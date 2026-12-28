"""Runtime drivers: Android Virtual Devices (AVD) and Redroid containers.

Both drivers only launch real processes/containers.  If the underlying
tooling is missing they raise RuntimeError - they never fake a device.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Optional

from .adb import AdbClient, AdbError

DEFAULT_AVD_IMAGE = "system-images;android-34;google_apis;x86_64"
AVD_VERSION_PRESETS = {
    "15": "system-images;android-35;google_apis;x86_64",
    "14": "system-images;android-34;google_apis;x86_64",
    "13": "system-images;android-33;google_apis;x86_64",
    "12": "system-images;android-31;google_apis;x86_64",
}
REDROID_VERSION_PRESETS = {
    "14": "redroid/redroid:14.0.0-latest",
    "13": "redroid/redroid:13.0.0-latest",
    "12": "redroid/redroid:12.0.0-latest",
    "11": "redroid/redroid:11.0.0-latest",
}
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _check_name(value: str, what: str) -> str:
    if not value or not _SAFE_NAME.match(value):
        raise RuntimeError(f"Invalid {what}: {value!r}")
    return value


class AvdDriver:
    def __init__(self, emulator_path: str = "emulator", avdmanager_path: str = "avdmanager",
                 adb: Optional[AdbClient] = None, log_dir: str = "/tmp/cpf-logs") -> None:
        self.emulator_path = emulator_path
        self.avdmanager_path = avdmanager_path
        self.adb = adb or AdbClient()
        self.log_dir = log_dir

    def _run(self, cmd: list[str], timeout: float = 60.0, stdin: bytes | None = None) -> str:
        try:
            proc = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise RuntimeError(f"{os.path.basename(cmd[0])} is not installed or not on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{os.path.basename(cmd[0])} timed out after {timeout}s") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip() or proc.stdout.decode("utf-8", "replace").strip()
            raise RuntimeError(err or f"{os.path.basename(cmd[0])} exited with code {proc.returncode}")
        return proc.stdout.decode("utf-8", "replace")

    def is_available(self) -> bool:
        try:
            self._run([self.emulator_path, "-version"], timeout=15)
            return True
        except RuntimeError:
            return False

    def list_avds(self) -> list[str]:
        out = self._run([self.emulator_path, "-list-avds"], timeout=20)
        return [ln.strip() for ln in out.splitlines() if ln.strip() and not ln.startswith(("INFO", "WARNING", "ERROR"))]

    def create_avd(self, name: str, system_image: str = DEFAULT_AVD_IMAGE,
                   device: str = "pixel_6", force: bool = False) -> str:
        _check_name(name, "AVD name")
        if name in self.list_avds():
            if force:
                self.delete_avd(name)
            else:
                return name
        cmd = [self.avdmanager_path, "create", "avd", "-n", name, "-k", system_image, "-d", device, "--force"]
        self._run(cmd, timeout=300, stdin=b"no\n")
        return name

    def delete_avd(self, name: str) -> None:
        _check_name(name, "AVD name")
        if name not in self.list_avds():
            return
        self._run([self.avdmanager_path, "delete", "avd", "-n", name], timeout=60)

    def start_avd(self, name: str, port: int, headless: bool = True, gpu: str = "swiftshader_indirect",
                  extra_args: Optional[list[str]] = None, log_path: Optional[str] = None) -> int:
        """Launch the emulator detached from the current process. Returns the PID."""
        _check_name(name, "AVD name")
        if not (5554 <= int(port) <= 5680) or int(port) % 2 != 0:
            raise RuntimeError(f"AVD console port must be an even number in 5554..5680, got {port}")
        if name not in self.list_avds():
            raise RuntimeError(f"AVD {name!r} does not exist on this host")
        cmd = [self.emulator_path, "-avd", name, "-port", str(port), "-no-snapshot-save",
               "-no-audio", "-no-boot-anim", "-gpu", gpu]
        if headless or not os.environ.get("DISPLAY"):
            cmd.append("-no-window")
        if extra_args:
            cmd.extend(extra_args)
        os.makedirs(self.log_dir, exist_ok=True)
        log_path = log_path or os.path.join(self.log_dir, f"{name}.log")
        log_file = open(log_path, "ab")
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log_file,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except FileNotFoundError as exc:
            raise RuntimeError("emulator is not installed or not on PATH") from exc
        finally:
            log_file.close()
        time.sleep(0.5)
        if proc.poll() is not None:
            raise RuntimeError(f"emulator exited immediately with code {proc.returncode}; see {log_path}")
        return proc.pid

    def stop_avd(self, serial: str) -> None:
        """Ask the emulator to shut down via the ADB console. Tolerates absence."""
        try:
            self.adb.emu_kill(serial)
        except AdbError:
            # If adb no longer sees the device there is nothing to stop.
            if self.adb.state_of(serial) is not None:
                raise

    def boot_completed(self, serial: str) -> bool:
        try:
            return self.adb.shell(serial, "getprop sys.boot_completed", timeout=8).strip() == "1"
        except AdbError:
            return False


class RedroidDriver:
    def __init__(self, docker_path: str = "docker", adb: Optional[AdbClient] = None) -> None:
        self.docker_path = docker_path
        self.adb = adb or AdbClient()

    def _run(self, args: list[str], timeout: float = 120.0) -> str:
        try:
            proc = subprocess.run([self.docker_path, *args], capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise RuntimeError("docker is not installed or not on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"docker {' '.join(args[:2])} timed out") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(err or f"docker exited with code {proc.returncode}")
        return proc.stdout.decode("utf-8", "replace").strip()

    @staticmethod
    def container_name(name: str) -> str:
        return f"cpf-{_check_name(name, 'container name')}"

    def is_available(self) -> bool:
        try:
            self._run(["version", "--format", "{{.Server.Version}}"], timeout=15)
            return True
        except RuntimeError:
            return False

    def is_running(self, name: str) -> bool:
        try:
            out = self._run(["inspect", "-f", "{{.State.Running}}", self.container_name(name)], timeout=15)
            return out.strip() == "true"
        except RuntimeError:
            return False

    def start(self, name: str, port: int, image: str = "redroid/redroid:11.0.0-latest",
              width: int = 720, height: int = 1280, dpi: int = 320, gpu_mode: str = "guest") -> None:
        container = self.container_name(name)
        # Remove a stale stopped container with the same name, if present.
        try:
            self._run(["rm", "-f", container], timeout=30)
        except RuntimeError:
            pass
        cmd = ["run", "-d", "--name", container, "--privileged",
               "-p", f"127.0.0.1:{int(port)}:5555", image,
               f"androidboot.redroid_width={int(width)}",
               f"androidboot.redroid_height={int(height)}",
               f"androidboot.redroid_dpi={int(dpi)}",
               f"androidboot.redroid_gpu_mode={gpu_mode}"]
        self._run(cmd, timeout=180)
        # Redroid exposes adb on the published port; connect the local adb server.
        address = f"127.0.0.1:{int(port)}"
        for _ in range(20):
            try:
                out = self.adb.connect(address)
                if "connected" in out or "already connected" in out:
                    break
            except AdbError:
                pass
            time.sleep(1.0)

    def stop(self, name: str) -> None:
        container = self.container_name(name)
        if not self.is_running(name):
            return
        self._run(["stop", "-t", "10", container], timeout=60)

    def remove(self, name: str) -> None:
        try:
            self._run(["rm", "-f", self.container_name(name)], timeout=60)
        except RuntimeError:
            pass
