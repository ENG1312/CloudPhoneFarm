"""Structured, allow-listed remote control commands executed over ADB.

This module is shared by the local runtime adapter and the host agent so both
enforce the same input validation and shell allowlist rules.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from .adb import AdbClient

_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$")
_FORBIDDEN_SHELL_CHARS = set(";&|$><\x60\\\n\r\t")
_MAX_TEXT = 2000


class ControlError(ValueError):
    """Invalid or not-allowed control request."""


def _require_int(params: dict[str, Any], key: str, lo: int = 0, hi: int = 20000) -> int:
    value = params.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ControlError(f"'{key}' must be a number")
    value = int(value)
    if not (lo <= value <= hi):
        raise ControlError(f"'{key}' must be between {lo} and {hi}")
    return value


def validate_shell_command(command: str, allowlist: Iterable[str]) -> str:
    cmd = (command or "").strip()
    if not cmd:
        raise ControlError("command must not be empty")
    if len(cmd) > 500:
        raise ControlError("command is too long (max 500 characters)")
    if any(ch in cmd for ch in _FORBIDDEN_SHELL_CHARS):
        raise ControlError("shell metacharacters are not allowed in commands")
    prefixes = [p.strip() for p in allowlist if p.strip()]
    for prefix in prefixes:
        if cmd == prefix or cmd.startswith(prefix + " ") or cmd.startswith(prefix + "=") or (
            prefix in ("am start", "am force-stop", "pm list", "pm path", "settings get")
            and cmd.startswith(prefix + " ")
        ):
            return cmd
    raise ControlError(
        "command is not allowed by the configured shell allowlist "
        f"(allowed prefixes: {', '.join(prefixes) or 'none'})"
    )


def execute_control(adb: AdbClient, serial: str, ctype: str, params: dict[str, Any],
                    shell_allowlist: Iterable[str]) -> dict[str, Any]:
    """Run one structured control command on a device and return its output."""
    params = params or {}
    if ctype == "tap":
        x = _require_int(params, "x")
        y = _require_int(params, "y")
        adb.tap(serial, x, y)
        return {"ok": True, "output": f"tap {x} {y}"}
    if ctype == "swipe":
        x1, y1 = _require_int(params, "x1"), _require_int(params, "y1")
        x2, y2 = _require_int(params, "x2"), _require_int(params, "y2")
        duration = int(params.get("duration_ms", 300)) if str(params.get("duration_ms", 300)).replace(".", "", 1).isdigit() else 300
        duration = max(50, min(duration, 10000))
        adb.swipe(serial, x1, y1, x2, y2, duration)
        return {"ok": True, "output": f"swipe {x1},{y1} -> {x2},{y2} ({duration}ms)"}
    if ctype == "text":
        text = params.get("text")
        if not isinstance(text, str) or not text:
            raise ControlError("'text' must be a non-empty string")
        if len(text) > _MAX_TEXT:
            raise ControlError(f"'text' is too long (max {_MAX_TEXT} characters)")
        adb.input_text(serial, text)
        return {"ok": True, "output": "text sent"}
    if ctype == "key":
        keycode = _require_int(params, "keycode", 0, 400)
        adb.keyevent(serial, keycode)
        return {"ok": True, "output": f"keyevent {keycode}"}
    if ctype in ("key_back", "key_home", "key_recents", "key_enter"):
        mapping = {"key_back": 4, "key_home": 3, "key_recents": 187, "key_enter": 66}
        adb.keyevent(serial, mapping[ctype])
        return {"ok": True, "output": f"keyevent {mapping[ctype]}"}
    if ctype == "open_app":
        package = str(params.get("package", "")).strip()
        if not _PACKAGE_RE.match(package):
            raise ControlError("'package' must be a valid Android package name (e.g. com.android.settings)")
        activity = params.get("activity")
        if activity is not None:
            activity = str(activity).strip()
            if not activity or not re.match(r"^[A-Za-z0-9_.$/]+$", activity):
                raise ControlError("'activity' contains invalid characters")
        output = adb.start_app(serial, package, activity)
        if "No activities found" in output or "Error" in output or "Exception" in output:
            raise ControlError(f"Could not start {package}: {output.strip()[:300]}")
        return {"ok": True, "output": f"started {package}"}
    if ctype == "close_app":
        package = str(params.get("package", "")).strip()
        if not _PACKAGE_RE.match(package):
            raise ControlError("'package' must be a valid Android package name")
        adb.force_stop(serial, package)
        return {"ok": True, "output": f"stopped {package}"}
    if ctype == "shell":
        cmd = validate_shell_command(str(params.get("command", "")), shell_allowlist)
        output = adb.shell(serial, cmd, timeout=25)
        return {"ok": True, "output": output[:20000]}
    raise ControlError(f"Unsupported control type: {ctype}")
