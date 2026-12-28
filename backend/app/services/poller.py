"""Background loops: device state reconciliation, host health and metrics collection."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select

from .. import serializers
from ..config import Settings, get_settings
from ..database import SessionLocal
from ..events import publish
from ..models import Device, DeviceMetric, Host
from ..utils import dumps, iso, utcnow
from .hosts import LocalAdapter, adapter_for_host

logger = logging.getLogger("cpf.poller")


def _build_adapters(db, settings: Settings):
    adapters: dict[int | None, Any] = {}
    if settings.local_runtime_enabled:
        adapters[None] = LocalAdapter(settings)
    hosts = db.scalars(select(Host)).all()
    for h in hosts:
        adapters[h.id] = adapter_for_host(h, settings)
    return adapters, hosts


async def _close_all(adapters: dict) -> None:
    for adapter in adapters.values():
        try:
            await adapter.aclose()
        except Exception:
            pass


async def poll_state_once(settings: Settings | None = None) -> None:
    """Observe every host over ADB and reconcile the stored device status with reality."""
    settings = settings or get_settings()
    db = SessionLocal()
    adapters: dict[int | None, Any] = {}
    try:
        adapters, hosts = _build_adapters(db, settings)
        host_ok: dict[int | None, bool] = {}
        observed: dict[int | None, dict[str, str]] = {}
        for key, adapter in adapters.items():
            try:
                devices = await adapter.list_devices()
                observed[key] = {str(d["serial"]): str(d["state"]) for d in devices}
                host_ok[key] = True
            except Exception as exc:
                observed[key] = {}
                host_ok[key] = False
                logger.debug("poll of host %s failed: %s", key, exc)

        now = utcnow()
        events: list[tuple[str, dict[str, Any]]] = []
        for h in hosts:
            ok = host_ok.get(h.id, False)
            new_status = "online" if ok else "offline"
            changed = h.status != new_status
            h.status = new_status
            if ok:
                h.last_seen = now
            if changed:
                events.append(("host.updated", serializers.host_out(h)))

        for d in db.scalars(select(Device)).all():
            key = d.host_id if d.host_id in adapters else None
            adapter = adapters.get(key)
            ok = host_ok.get(key, False) if adapter is not None else False
            changed = await _reconcile(d, adapter, ok, observed.get(key, {}), now, settings)
            if changed:
                events.append(("device.updated", serializers.device_out(d)))

        db.commit()
        for event_type, data in events:
            await publish(event_type, data)
    finally:
        await _close_all(adapters)
        db.close()


async def _reconcile(d: Device, adapter, host_ok: bool, observed: dict[str, str],
                     now, settings: Settings) -> bool:
    old_status, old_detail, old_version = d.status, d.status_detail, d.android_version
    status, detail = d.status, d.status_detail

    if adapter is None:
        if d.desired_state == "running":
            status, detail = "offline", "No runtime is available for this device's host"
        else:
            status, detail = "stopped", None
    elif not host_ok:
        status, detail = "offline", "Host unreachable - device state unknown"
    else:
        state = observed.get(d.adb_serial)
        age = (now - d.last_action_at).total_seconds() if d.last_action_at else 10 ** 9
        if d.engine == "external" or d.desired_state == "running":
            if state is None and d.engine == "redroid" and d.status in ("running", "starting", "offline"):
                # The agent may have restarted and lost its adb tcp connection.
                try:
                    res = await adapter.connect(d.adb_serial)
                    state = res.get("state") if isinstance(res, dict) else None
                except Exception:
                    state = None
            if state is None:
                if d.status == "starting" and age < settings.boot_timeout_seconds:
                    status, detail = "starting", "Waiting for the device to appear in ADB"
                elif d.status == "stopping":
                    status, detail = "offline", "Device is no longer visible"
                else:
                    status, detail = "offline", "Device is not visible to ADB"
            elif state == "device":
                d.last_seen = now
                if d.status in ("starting", "offline", "error"):
                    try:
                        st = await adapter.get_state(d.adb_serial)
                    except Exception:
                        st = {"state": state, "boot_completed": False}
                    booted = bool(st.get("boot_completed"))
                    if booted:
                        status, detail = "running", None
                        d.last_error = None
                        if st.get("android_version"):
                            d.android_version = str(st["android_version"])
                        if st.get("resolution"):
                            d.resolution = str(st["resolution"])
                    elif d.status == "starting" and age < settings.boot_timeout_seconds:
                        status, detail = "starting", "Booting Android"
                    elif d.status == "error" and d.desired_state == "running" and age > settings.boot_timeout_seconds:
                        status, detail = "error", "Android has not finished booting; see host logs"
                    else:
                        status, detail = "starting", "Booting Android"
                else:
                    status, detail = "running", None
            elif state in ("offline", "unauthorized"):
                if d.status == "starting" and age < settings.boot_timeout_seconds:
                    status, detail = "starting", f"ADB state: {state}"
                else:
                    status, detail = "error", f"ADB reports the device as '{state}'"
            else:
                status, detail = "error", f"ADB reports unexpected state '{state}'"
        else:  # desired_state == "stopped"
            if state is None:
                if d.status == "error":
                    pass  # keep the last failure visible until the next action
                else:
                    status, detail = "stopped", None
            elif d.status == "stopping" and age < settings.stop_timeout_seconds:
                status, detail = "stopping", "Waiting for the device to shut down"
            else:
                status, detail = "error", f"Device is still visible to ADB ({state}) after a stop request"

    changed = (status != old_status) or (detail != old_detail) or (d.android_version != old_version)
    d.status, d.status_detail = status, detail
    if changed:
        d.updated_at = now
    return changed


async def collect_metrics_once(settings: Settings | None = None) -> None:
    """Sample CPU/RAM/storage/battery for every running device and store the samples."""
    settings = settings or get_settings()
    db = SessionLocal()
    adapters: dict[int | None, Any] = {}
    try:
        adapters, _hosts = _build_adapters(db, settings)
        devices = db.scalars(select(Device).where(Device.status == "running")).all()
        by_key: dict[int | None, list[Device]] = {}
        for d in devices:
            by_key.setdefault(d.host_id if d.host_id in adapters else None, []).append(d)
        now = utcnow()
        for key, devs in by_key.items():
            adapter = adapters.get(key)
            if adapter is None:
                continue
            sem = asyncio.Semaphore(8)

            async def sample(dev: Device) -> None:
                async with sem:
                    try:
                        m = await adapter.metrics(dev.adb_serial)
                    except Exception as exc:
                        logger.debug("metrics for %s failed: %s", dev.id, exc)
                        return
                    db.add(DeviceMetric(
                        device_id=dev.id, ts=now, cpu_percent=m.get("cpu_percent"),
                        mem_used_mb=m.get("mem_used_mb"), mem_total_mb=m.get("mem_total_mb"),
                        storage_used_mb=m.get("storage_used_mb"), storage_total_mb=m.get("storage_total_mb"),
                        battery_level=m.get("battery_level"), online=True))
                    if m.get("android_version"):
                        dev.android_version = str(m["android_version"])
                    if m.get("resolution"):
                        dev.resolution = str(m["resolution"])
                    await publish("device.metrics", {
                        "device_id": dev.id, "name": dev.name, "ts": iso(now),
                        "cpu_percent": m.get("cpu_percent"), "mem_used_mb": m.get("mem_used_mb"),
                        "mem_total_mb": m.get("mem_total_mb"), "storage_used_mb": m.get("storage_used_mb"),
                        "storage_total_mb": m.get("storage_total_mb"), "battery_level": m.get("battery_level"),
                        "online": True,
                    })

            await asyncio.gather(*(sample(d) for d in devs))
        db.commit()

        cutoff = now - timedelta(hours=settings.metrics_retention_hours)
        db.execute(delete(DeviceMetric).where(DeviceMetric.ts < cutoff))
        db.commit()
    finally:
        await _close_all(adapters)
        db.close()


async def check_all_hosts(settings: Settings | None = None) -> None:
    """Refresh host health metadata (tool availability, CPU count, Appium URL)."""
    settings = settings or get_settings()
    db = SessionLocal()
    try:
        now = utcnow()
        for h in db.scalars(select(Host)).all():
            adapter = adapter_for_host(h, settings)
            try:
                info = await adapter.health()
                h.status = "online"
                h.last_seen = now
                h.info_json = dumps(info)
            except Exception as exc:
                h.status = "offline"
                h.info_json = dumps({"error": str(exc)[:300]})
            finally:
                await adapter.aclose()
            await publish("host.updated", serializers.host_out(h))
        db.commit()
    finally:
        db.close()


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


async def state_loop(stop: asyncio.Event) -> None:
    settings = get_settings()
    while not stop.is_set():
        try:
            await poll_state_once(settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("state poll failed")
        await _wait(stop, settings.poll_interval_seconds)


async def metrics_loop(stop: asyncio.Event) -> None:
    settings = get_settings()
    await _wait(stop, min(5.0, settings.metrics_interval_seconds))
    while not stop.is_set():
        try:
            await collect_metrics_once(settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("metrics collection failed")
        await _wait(stop, settings.metrics_interval_seconds)


async def health_loop(stop: asyncio.Event) -> None:
    settings = get_settings()
    while not stop.is_set():
        try:
            await check_all_hosts(settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("host health check failed")
        await _wait(stop, settings.host_health_interval_seconds)
