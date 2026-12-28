"""Thin, dependency-free wrapper around the Android Debug Bridge CLI.

Every command is executed as `adb ...` on the machine that owns the device
(the control plane for a local runtime, or a host agent for remote hosts).
No network service is opened by this module.
"""
from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any


class AdbError(RuntimeError):
    """Raised when an adb invocation fails or adb is not installed."""


@dataclass
class AdbDevice:
    serial: str
    state: str
    details: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"serial": self.serial, "state": self.state, "details": self.details}


class AdbClient:
    def __init__(self, adb_path: str = "adb", default_timeout: float = 20.0) -> None:
        self.adb_path = adb_path
        self.default_timeout = default_timeout

    # -- low level -----------------------------------------------------------
    def _run(self, args: list[str], timeout: float | None = None, binary: bool = False,
             stdin: bytes | None = None) -> bytes | str:
        cmd = [self.adb_path, *args]
        try:
            proc = subprocess.run(
                cmd,
                input=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout or self.default_timeout,
            )
        except FileNotFoundError as exc:
            raise AdbError(f"adb executable not found: {self.adb_path}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb timed out after {timeout or self.default_timeout}s: {' '.join(args)}") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise AdbError(err or f"adb exited with code {proc.returncode}: {' '.join(args)}")
        return proc.stdout if binary else proc.stdout.decode("utf-8", "replace")

    def is_available(self) -> bool:
        try:
            self._run(["version"], timeout=8)
            return True
        except AdbError:
            return False

    # -- device discovery ----------------------------------------------------
    def list_devices(self) -> list[AdbDevice]:
        out = str(self._run(["devices", "-l"], timeout=15))
        devices: list[AdbDevice] = []
        for line in out.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices") or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            details: dict[str, str] = {}
            for token in parts[2:]:
                if ":" in token:
                    key, _, value = token.partition(":")
                    details[key] = value
            devices.append(AdbDevice(serial=serial, state=state, details=details))
        return devices

    def state_of(self, serial: str) -> str | None:
        for dev in self.list_devices():
            if dev.serial == serial:
                return dev.state
        return None

    def connect(self, address: str) -> str:
        return str(self._run(["connect", address], timeout=15)).strip()

    def disconnect(self, address: str) -> str:
        return str(self._run(["disconnect", address], timeout=15)).strip()

    # -- shell & capture -----------------------------------------------------
    def shell(self, serial: str, command: str, timeout: float | None = None) -> str:
        return str(self._run(["-s", serial, "shell", command], timeout=timeout))

    def exec_out(self, serial: str, args: list[str], timeout: float | None = None) -> bytes:
        return bytes(self._run(["-s", serial, "exec-out", *args], timeout=timeout, binary=True))

    def screencap(self, serial: str, retries: int = 2, timeout: float = 20.0) -> bytes:
        """Return a PNG screenshot.  Raises AdbError when the device is not usable."""
        last_error = "no screenshot captured"
        for attempt in range(retries + 1):
            try:
                data = self.exec_out(serial, ["screencap", "-p"], timeout=timeout)
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    return data
                last_error = "device returned a non-PNG response (screen may be secure or offline)"
            except AdbError as exc:
                last_error = str(exc)
            if attempt < retries:
                time.sleep(0.4)
        raise AdbError(last_error)

    def wait_for_state(self, serial: str, target: str = "device", timeout: float = 90.0,
                       interval: float = 1.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if self.state_of(serial) == target:
                    return True
            except AdbError:
                pass
            time.sleep(interval)
        return False

    # -- input ---------------------------------------------------------------
    def tap(self, serial: str, x: int, y: int) -> None:
        self.shell(serial, f"input tap {int(x)} {int(y)}")

    def swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.shell(serial, f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(duration_ms)}")

    def input_text(self, serial: str, text: str) -> None:
        # `input text` treats %s as a space; the whole argument is quoted for
        # the device shell so no metacharacters can break out.
        safe = text.replace(" ", "%s")
        self.shell(serial, f"input text {shlex.quote(safe)}")

    def keyevent(self, serial: str, keycode: int) -> None:
        self.shell(serial, f"input keyevent {int(keycode)}")

    # -- apps ----------------------------------------------------------------
    def start_app(self, serial: str, package: str, activity: str | None = None) -> str:
        if activity:
            component = activity if "/" in activity else f"{package}/{activity}"
            return self.shell(serial, f"am start -n {shlex.quote(component)}")
        # monkey resolves the launcher activity without needing to know it.
        return self.shell(serial, f"monkey -p {shlex.quote(package)} -c android.intent.category.LAUNCHER 1")

    def force_stop(self, serial: str, package: str) -> str:
        return self.shell(serial, f"am force-stop {shlex.quote(package)}")

    def install_apk(self, serial: str, apk_path: str) -> str:
        return str(self._run(["-s", serial, "install", "-r", apk_path], timeout=180))

    # -- emulator console ----------------------------------------------------
    def emu_kill(self, serial: str) -> None:
        self._run(["-s", serial, "emu", "kill"], timeout=15)
