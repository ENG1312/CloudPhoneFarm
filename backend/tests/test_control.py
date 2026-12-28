import pytest

from cpf_runtime.control import ControlError, execute_control, validate_shell_command


class FakeAdb:
    """Records calls instead of talking to a real device."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def tap(self, serial, x, y):
        self.calls.append(("tap", serial, x, y))

    def swipe(self, serial, x1, y1, x2, y2, duration_ms=300):
        self.calls.append(("swipe", serial, x1, y1, x2, y2, duration_ms))

    def input_text(self, serial, text):
        self.calls.append(("text", serial, text))

    def keyevent(self, serial, keycode):
        self.calls.append(("keyevent", serial, keycode))

    def start_app(self, serial, package, activity=None):
        self.calls.append(("start_app", serial, package, activity))
        return "Starting: Intent { act=android.intent.action.MAIN }"

    def force_stop(self, serial, package):
        self.calls.append(("force_stop", serial, package))
        return ""

    def shell(self, serial, command, timeout=None):
        self.calls.append(("shell", serial, command))
        return "ok"


ALLOW = ["getprop", "dumpsys", "pm list", "settings get", "wm", "am start", "am force-stop", "input", "ls"]


def test_tap_and_swipe_dispatch():
    adb = FakeAdb()
    assert execute_control(adb, "emulator-5554", "tap", {"x": 10, "y": 20}, ALLOW)["ok"] is True
    execute_control(adb, "emulator-5554", "swipe", {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "duration_ms": 10000}, ALLOW)
    assert adb.calls[0] == ("tap", "emulator-5554", 10, 20)
    # duration is clamped to the 50..10000 range
    assert adb.calls[1] == ("swipe", "emulator-5554", 1, 2, 3, 4, 10000)


def test_tap_rejects_out_of_range_and_non_numeric():
    adb = FakeAdb()
    with pytest.raises(ControlError):
        execute_control(adb, "s", "tap", {"x": 999999, "y": 0}, ALLOW)
    with pytest.raises(ControlError):
        execute_control(adb, "s", "tap", {"x": "10", "y": 0}, ALLOW)
    assert adb.calls == []


def test_key_and_text_and_app_lifecycle():
    adb = FakeAdb()
    execute_control(adb, "s", "key_back", {}, ALLOW)
    execute_control(adb, "s", "text", {"text": "hello world"}, ALLOW)
    execute_control(adb, "s", "open_app", {"package": "com.android.settings"}, ALLOW)
    execute_control(adb, "s", "close_app", {"package": "com.android.settings"}, ALLOW)
    assert ("keyevent", "s", 4) in adb.calls
    assert ("text", "s", "hello world") in adb.calls
    assert ("start_app", "s", "com.android.settings", None) in adb.calls
    assert ("force_stop", "s", "com.android.settings") in adb.calls


def test_open_app_rejects_bad_package():
    adb = FakeAdb()
    for pkg in ("", "settings", "com..bad", "com.app; reboot"):
        with pytest.raises(ControlError):
            execute_control(adb, "s", "open_app", {"package": pkg}, ALLOW)
    assert adb.calls == []


def test_unknown_control_type():
    with pytest.raises(ControlError):
        execute_control(FakeAdb(), "s", "reboot", {}, ALLOW)


def test_shell_allowlist_accepts_prefixes_and_rejects_metacharacters():
    assert validate_shell_command("getprop ro.build.version.release", ALLOW) == "getprop ro.build.version.release"
    assert validate_shell_command("pm list packages", ALLOW) == "pm list packages"
    bt = chr(96)
    for bad in (
        "reboot",
        "rm -rf /",
        "getprop ro.x; reboot",
        "getprop ro.x && reboot",
        "getprop $(reboot)",
        "getprop " + bt + "reboot" + bt,
        "getprop ro.x | sh",
        "getprop ro.x > /sdcard/x",
        "getpropro.x",
        "",
    ):
        with pytest.raises(ControlError):
            validate_shell_command(bad, ALLOW)


def test_shell_control_returns_output():
    adb = FakeAdb()
    out = execute_control(adb, "s", "shell", {"command": "dumpsys battery"}, ALLOW)
    assert out == {"ok": True, "output": "ok"}
    assert adb.calls[-1] == ("shell", "s", "dumpsys battery")
