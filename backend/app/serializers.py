"""ORM -> API dict conversion (single place for response shaping)."""
from __future__ import annotations

from typing import Any

from . import models
from .utils import iso, loads


def user_out(u: models.User) -> dict[str, Any]:
    return {"id": u.id, "email": u.email, "role": u.role, "is_active": u.is_active,
            "created_at": iso(u.created_at) or ""}


def host_out(h: models.Host, device_count: int = 0) -> dict[str, Any]:
    return {"id": h.id, "name": h.name, "base_url": h.base_url, "appium_url": h.appium_url,
            "status": h.status, "info": loads(h.info_json, {}), "last_seen": iso(h.last_seen),
            "created_at": iso(h.created_at) or "", "device_count": device_count}


def device_out(d: models.Device) -> dict[str, Any]:
    return {
        "id": d.id, "name": d.name, "host_id": d.host_id,
        "host_name": d.host.name if d.host is not None else None,
        "engine": d.engine, "adb_serial": d.adb_serial, "android_version": d.android_version,
        "status": d.status, "status_detail": d.status_detail, "desired_state": d.desired_state,
        "config": loads(d.config_json, {}), "cpu_cores": d.cpu_cores, "memory_mb": d.memory_mb,
        "resolution": d.resolution, "last_seen": iso(d.last_seen), "last_error": d.last_error,
        "last_action_at": iso(d.last_action_at), "created_at": iso(d.created_at) or "",
        "updated_at": iso(d.updated_at) or "",
    }


def group_out(g: models.Group) -> dict[str, Any]:
    ids = [d.id for d in g.devices]
    return {"id": g.id, "name": g.name, "description": g.description, "device_ids": ids,
            "device_count": len(ids), "created_at": iso(g.created_at) or ""}


def workflow_out(w: models.Workflow) -> dict[str, Any]:
    return {"id": w.id, "name": w.name, "description": w.description,
            "steps": loads(w.steps_json, []), "schedule_cron": w.schedule_cron, "enabled": w.enabled,
            "target_group_id": w.target_group_id, "next_run_at": iso(w.next_run_at),
            "created_by": w.created_by, "created_at": iso(w.created_at) or "",
            "updated_at": iso(w.updated_at) or ""}


def run_out(r: models.AutomationRun, include_log: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": r.id, "workflow_id": r.workflow_id, "workflow_name": r.workflow_name,
        "device_id": r.device_id, "device_name": r.device_name, "status": r.status,
        "trigger": r.trigger, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
        "error": r.error, "created_at": iso(r.created_at) or "",
    }
    if include_log:
        data["log"] = r.log
    return data


def metric_out(m: models.DeviceMetric) -> dict[str, Any]:
    return {"ts": iso(m.ts) or "", "cpu_percent": m.cpu_percent, "mem_used_mb": m.mem_used_mb,
            "mem_total_mb": m.mem_total_mb, "storage_used_mb": m.storage_used_mb,
            "storage_total_mb": m.storage_total_mb, "battery_level": m.battery_level,
            "online": m.online}


def audit_out(a: models.AuditLog) -> dict[str, Any]:
    return {"id": a.id, "ts": iso(a.ts) or "", "user_email": a.user_email, "action": a.action,
            "target_type": a.target_type, "target_id": a.target_id,
            "detail": loads(a.detail_json, {}), "ip": a.ip}
