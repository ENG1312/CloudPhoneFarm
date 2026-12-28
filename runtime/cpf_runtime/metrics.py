"""Parsers and collectors for Android device metrics (pure + adb-backed)."""
from __future__ import annotations

import time
from typing import Any, Optional

from .adb import AdbClient, AdbError


def parse_meminfo(text: str) -> tuple[Optional[float], Optional[float]]:
    """Return (total_mb, available_mb) from /proc/meminfo output."""
    total_kb: Optional[int] = None
    avail_kb: Optional[int] = None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        if parts[0] == "MemTotal:":
            total_kb = int(parts[1])
        elif parts[0] == "MemAvailable:":
            avail_kb = int(parts[1])
    if total_kb is None:
        return None, None
    total_mb = round(total_kb / 1024.0, 1)
    avail_mb = round(avail_kb / 1024.0, 1) if avail_kb is not None else None
    return total_mb, avail_mb


def parse_df(text: str) -> tuple[Optional[float], Optional[float]]:
    """Return (total_mb, used_mb) for the /data mount from `df -k /data`."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    target = None
    for ln in reversed(lines):
        parts = ln.split()
        if len(parts) >= 6 and parts[-1] == "/data":
            target = parts
            break
    if target is None and len(lines) >= 2:
        parts = lines[-1].split()
        if len(parts) >= 4 and parts[1].isdigit():
            target = parts
    if target is None:
        return None, None
    try:
        total_mb = round(int(target[1]) / 1024.0, 1)
        used_mb = round(int(target[2]) / 1024.0, 1)
    except (ValueError, IndexError):
        return None, None
    return total_mb, used_mb


def parse_cpu_stat(text: str) -> Optional[tuple[int, int]]:
    """Return (idle_jiffies, total_jiffies) from the aggregate cpu line of /proc/stat."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            fields = line.split()[1:]
            try:
                values = [int(v) for v in fields]
            except ValueError:
                return None
            if len(values) < 4:
                return None
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            return idle, sum(values)
    return None


def cpu_percent_between(prev: tuple[int, int], cur: tuple[int, int]) -> Optional[float]:
    idle_delta = cur[0] - prev[0]
    total_delta = cur[1] - prev[1]
    if total_delta <= 0:
        return None
    busy = max(0, total_delta - idle_delta)
    return round(busy / total_delta * 100.0, 1)


def parse_wm_size(text: str) -> Optional[str]:
    """Extract 'Physical size: 1080x2400' -> '1080x2400'."""
    for line in text.splitlines():
        if "Physical size:" in line:
            size = line.split("Physical size:", 1)[1].strip()
            if "x" in size:
                return size
    for line in text.splitlines():
        if ":" in line and "x" in line.split(":", 1)[1]:
            return line.split(":", 1)[1].strip()
    return None


def parse_battery_level(text: str) -> Optional[int]:
    for line in text.splitlines():
        if "level:" in line:
            try:
                return int(line.split("level:", 1)[1].strip().split()[0])
            except (ValueError, IndexError):
                return None
    return None


def collect_metrics(adb: AdbClient, serial: str) -> dict[str, Any]:
    """Read live metrics from a device over ADB.

    Each field is collected independently; a failure in one does not discard
    the others.  All values are observations, never estimates.
    """
    result: dict[str, Any] = {
        "serial": serial,
        "cpu_percent": None,
        "mem_used_mb": None,
        "mem_total_mb": None,
        "storage_used_mb": None,
        "storage_total_mb": None,
        "battery_level": None,
        "android_version": None,
        "model": None,
        "resolution": None,
    }
    try:
        mem_total, mem_avail = parse_meminfo(adb.shell(serial, "cat /proc/meminfo"))
        result["mem_total_mb"] = mem_total
        if mem_total is not None and mem_avail is not None:
            result["mem_used_mb"] = round(mem_total - mem_avail, 1)
    except AdbError:
        pass
    try:
        total, used = parse_df(adb.shell(serial, "df -k /data"))
        result["storage_total_mb"], result["storage_used_mb"] = total, used
    except AdbError:
        pass
    try:
        result["battery_level"] = parse_battery_level(adb.shell(serial, "dumpsys battery"))
    except AdbError:
        pass
    try:
        first = parse_cpu_stat(adb.shell(serial, "cat /proc/stat"))
        if first is not None:
            time.sleep(0.25)
            second = parse_cpu_stat(adb.shell(serial, "cat /proc/stat"))
            if second is not None:
                result["cpu_percent"] = cpu_percent_between(first, second)
    except AdbError:
        pass
    try:
        result["android_version"] = adb.shell(serial, "getprop ro.build.version.release").strip() or None
        result["model"] = adb.shell(serial, "getprop ro.product.model").strip() or None
        result["resolution"] = parse_wm_size(adb.shell(serial, "wm size"))
    except AdbError:
        pass
    return result
