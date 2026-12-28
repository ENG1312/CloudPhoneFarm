"""Device orchestration: provisioning, lifecycle actions, control and observation."""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from cpf_runtime.control import ControlError, validate_shell_command

from .. import serializers
from ..config import Settings, get_settings
from ..events import publish
from ..models import Device, Host
from ..schemas import DeviceCreate
from ..utils import dumps, loads, utcnow
from .errors import DeviceActionError
from .hosts import LocalAdapter, adapter_for_host, get_adapter

logger = logging.getLogger("cpf.devices")


def _avd_version(system_image: str) -> str:
    m = re.search(r"android-(\d+)", system_image or "")
    if m:
        return {"35": "15", "34": "14", "33": "13", "31": "12", "30": "11"}.get(m.group(1), "unknown")
    return "unknown"


def _default_android_version(engine: str, config: dict[str, Any]) -> str:
    if engine == "avd":
        return _avd_version(str(config.get("system_image") or "android-34"))
    if engine == "redroid":
        m = re.search(r"redroid:(\d+)", str(config.get("image") or ""))
        return m.group(1) if m else "11"
    return "unknown"


def _host_filter(host_id: int | None):
    return Device.host_id.is_(None) if host_id is None else Device.host_id == host_id


def allocate_port(db: Session, host_id: int | None) -> int:
    """Allocate a unique even emulator console port for this host."""
    used: set[int] = set()
    for d in db.scalars(select(Device).where(_host_filter(host_id))):
        cfg = loads(d.config_json, {})
        try:
            if cfg.get("port") is not None:
                used.add(int(cfg["port"]))
        except (TypeError, ValueError):
            continue
    for port in range(5554, 5680, 2):
        if port not in used:
            return port
    raise DeviceActionError(409, "No free emulator ports left on this host (max 63 devices per host)")


async def create_device(db: Session, payload: DeviceCreate, settings: Settings | None = None) -> Device:
    settings = settings or get_settings()
    host: Host | None = None
    if payload.host_id is not None:
        host = db.get(Host, payload.host_id)
        if host is None:
            raise DeviceActionError(404, "Host not found")
        adapter = adapter_for_host(host, settings)
    else:
        if not settings.local_runtime_enabled:
            raise DeviceActionError(
                409, "Local runtime is disabled on this control plane. Register a host agent and select it.")
        adapter = LocalAdapter(settings)

    device_id = uuid.uuid4().hex
    port = allocate_port(db, payload.host_id) if payload.engine in ("avd", "redroid") else 0
    try:
        result = await adapter.provision(name=payload.name, engine=payload.engine, port=port,
                                         config=payload.config, device_id=device_id)
        ext_state: dict[str, Any] | None = None
        if payload.engine == "external":
            ext_state = await adapter.get_state(result["serial"])
    finally:
        await adapter.aclose()

    serial = str(result["serial"])
    cfg = dict(result.get("config") or payload.config)
    existing = db.scalars(select(Device).where(_host_filter(payload.host_id), Device.adb_serial == serial)).first()
    if existing is not None:
        raise DeviceActionError(409, f"A device with ADB serial '{serial}' already exists on this host")

    android_version = (payload.android_version or "").strip() or _default_android_version(payload.engine, cfg)
    now = utcnow()
    device = Device(
        id=device_id, name=payload.name, host_id=payload.host_id, engine=payload.engine,
        adb_serial=serial, android_version=android_version, config_json=dumps(cfg),
        cpu_cores=payload.cpu_cores, memory_mb=payload.memory_mb,
    )
    if payload.engine == "external" and ext_state is not None:
        state = ext_state.get("state")
        device.desired_state = "running"
        device.last_action_at = now
        if state == "device":
            device.status = "running"
            device.last_seen = now
            if ext_state.get("android_version"):
                device.android_version = str(ext_state["android_version"])
            if ext_state.get("resolution"):
                device.resolution = str(ext_state["resolution"])
        elif state:
            device.status = "error"
            device.status_detail = f"ADB reports the device as '{state}'"
        else:
            device.status = "offline"
            device.status_detail = "Device is not visible to ADB"
    db.add(device)
    db.commit()
    db.refresh(device)
    await publish("device.created", serializers.device_out(device))
    return device


async def start_device(db: Session, device: Device, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if device.desired_state == "running" and device.status in ("starting", "running"):
        return {"ok": True, "message": f"Device is already {device.status}"}
    now = utcnow()
    device.desired_state = "running"
    device.status = "starting"
    device.status_detail = "Start requested"
    device.last_action_at = now
    device.last_error = None
    device.updated_at = now
    db.commit()
    await publish("device.updated", serializers.device_out(device))

    adapter = None
    try:
        adapter = get_adapter(db, device, settings)
        result = await adapter.start(device.adb_serial, device.engine, loads(device.config_json, {}))
        return {"ok": True, "message": str(result.get("detail") or "Start requested; waiting for Android to boot")}
    except DeviceActionError as exc:
        device.status = "error"
        device.status_detail = exc.detail
        device.last_error = exc.detail
        if device.engine != "external":
            device.desired_state = "stopped"
        device.updated_at = utcnow()
        db.commit()
        await publish("device.updated", serializers.device_out(device))
        raise
    except Exception as exc:  # unexpected adapter failure
        logger.exception("start_device failed")
        detail = f"Unexpected start failure: {exc}"
        device.status = "error"
        device.status_detail = detail
        device.last_error = detail
        if device.engine != "external":
            device.desired_state = "stopped"
        device.updated_at = utcnow()
        db.commit()
        await publish("device.updated", serializers.device_out(device))
        raise DeviceActionError(500, detail)
    finally:
        if adapter is not None:
            await adapter.aclose()


async def stop_device(db: Session, device: Device, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if device.engine == "external":
        raise DeviceActionError(409, "External devices are not stopped by CloudPhoneFarm; they are only observed.")
    if device.status == "stopped" and device.desired_state == "stopped":
        return {"ok": True, "message": "Device is already stopped"}
    now = utcnow()
    device.desired_state = "stopped"
    device.status = "stopping"
    device.status_detail = "Stop requested"
    device.last_action_at = now
    device.updated_at = now
    db.commit()
    await publish("device.updated", serializers.device_out(device))

    adapter = None
    try:
        adapter = get_adapter(db, device, settings)
        result = await adapter.stop(device.adb_serial, device.engine, loads(device.config_json, {}))
        return {"ok": True, "message": str(result.get("detail") or "Stop requested")}
    except DeviceActionError as exc:
        observed: set[str] = set()
        if adapter is not None:
            try:
                observed = {d["serial"] for d in await adapter.list_devices()}
            except Exception:
                observed = set()
        if device.adb_serial not in observed:
            # The instance is already gone from ADB, so the device is stopped.
            device.status = "stopped"
            device.status_detail = None
            device.updated_at = utcnow()
            db.commit()
            await publish("device.updated", serializers.device_out(device))
            return {"ok": True, "message": "Device stopped"}
        device.status = "error"
        device.status_detail = exc.detail
        device.last_error = exc.detail
        device.desired_state = "running"
        device.updated_at = utcnow()
        db.commit()
        await publish("device.updated", serializers.device_out(device))
        raise
    finally:
        if adapter is not None:
            await adapter.aclose()


async def restart_device(db: Session, device: Device, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if device.engine == "external":
        raise DeviceActionError(409, "External devices cannot be restarted; they are only observed.")
    if device.status in ("starting", "running"):
        await stop_device(db, device, settings)
        adapter = None
        try:
            adapter = get_adapter(db, device, settings)
            deadline = time.monotonic() + settings.stop_timeout_seconds
            while time.monotonic() < deadline:
                observed = {d["serial"] for d in await adapter.list_devices()}
                if device.adb_serial not in observed:
                    break
                await asyncio.sleep(1.5)
            else:
                detail = "Restart aborted: device did not stop within the timeout"
                device.status = "error"
                device.status_detail = detail
                device.last_error = detail
                device.updated_at = utcnow()
                db.commit()
                await publish("device.updated", serializers.device_out(device))
                raise DeviceActionError(504, detail)
        finally:
            if adapter is not None:
                await adapter.aclose()
        device.status = "stopped"
        device.desired_state = "stopped"
        device.updated_at = utcnow()
        db.commit()
    return await start_device(db, device, settings)


async def delete_device(db: Session, device: Device, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    name = device.name
    device_id = device.id
    if device.host_id is None and not settings.local_runtime_enabled:
        # Nothing can be running locally; just remove the record.
        data = serializers.device_out(device)
        db.delete(device)
        db.commit()
        await publish("device.deleted", {"id": device_id})
        return {"ok": True, "message": f"Device '{name}' deleted"}
    adapter = None
    try:
        adapter = get_adapter(db, device, settings)
        await adapter.remove(device.adb_serial, device.engine, loads(device.config_json, {}))
    except DeviceActionError as exc:
        raise DeviceActionError(exc.status_code, f"Cannot delete device: {exc.detail}")
    finally:
        if adapter is not None:
            await adapter.aclose()
    db.delete(device)
    db.commit()
    await publish("device.deleted", {"id": device_id})
    return {"ok": True, "message": f"Device '{name}' deleted"}


async def control_device(db: Session, device: Device, ctype: str, params: dict[str, Any],
                         settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if device.status != "running":
        raise DeviceActionError(
            409, f"Device '{device.name}' is not running (status: {device.status}). "
                 "Start it and wait until it is running before sending controls.")
    adapter = get_adapter(db, device, settings)
    try:
        return await adapter.control(device.adb_serial, ctype, params)
    finally:
        await adapter.aclose()


async def shell_device(db: Session, device: Device, command: str, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    if device.status != "running":
        raise DeviceActionError(409, f"Device '{device.name}' is not running (status: {device.status}).")
    try:
        cmd = validate_shell_command(command, settings.shell_allowlist)
    except ControlError as exc:
        raise DeviceActionError(400, str(exc))
    adapter = get_adapter(db, device, settings)
    try:
        return await adapter.shell(device.adb_serial, cmd)
    finally:
        await adapter.aclose()


async def screenshot_device(db: Session, device: Device, settings: Settings | None = None) -> bytes:
    settings = settings or get_settings()
    if device.status != "running":
        raise DeviceActionError(409, f"Device '{device.name}' is not running (status: {device.status}).")
    adapter = get_adapter(db, device, settings)
    try:
        return await adapter.screenshot(device.adb_serial)
    finally:
        await adapter.aclose()
