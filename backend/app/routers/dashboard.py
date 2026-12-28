"""Dashboard summary aggregates."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import AutomationRun, Device, DeviceMetric, Host, User
from ..schemas import DashboardSummary
from ..utils import utcnow

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardSummary)
def summary(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    counts = dict(db.execute(select(Device.status, func.count()).group_by(Device.status)).all())
    total_devices = sum(int(v) for v in counts.values())
    host_total = int(db.scalar(select(func.count()).select_from(Host)) or 0)
    hosts_online = int(db.scalar(select(func.count()).select_from(Host).where(Host.status == "online")) or 0)

    running_tasks = int(db.scalar(select(func.count()).select_from(AutomationRun).where(
        AutomationRun.status.in_(("queued", "running")))) or 0)
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    failed_today = int(db.scalar(select(func.count()).select_from(AutomationRun).where(
        AutomationRun.status == "failed", AutomationRun.finished_at >= today)) or 0)
    passed_today = int(db.scalar(select(func.count()).select_from(AutomationRun).where(
        AutomationRun.status == "passed", AutomationRun.finished_at >= today)) or 0)

    # Averages over the most recent sample of each running device in the last 5 minutes.
    since = utcnow() - timedelta(minutes=5)
    rows = db.scalars(select(DeviceMetric).where(DeviceMetric.ts >= since)
                      .order_by(DeviceMetric.ts.asc())).all()
    latest: dict[str, DeviceMetric] = {}
    for m in rows:
        latest[m.device_id] = m
    cpus = [m.cpu_percent for m in latest.values() if m.cpu_percent is not None]
    mem_pcts = [m.mem_used_mb / m.mem_total_mb * 100.0 for m in latest.values()
                if m.mem_used_mb is not None and m.mem_total_mb]
    storage = [m.storage_used_mb for m in latest.values() if m.storage_used_mb is not None]

    return {
        "total_devices": total_devices,
        "running": int(counts.get("running", 0)),
        "stopped": int(counts.get("stopped", 0)),
        "starting": int(counts.get("starting", 0)) + int(counts.get("stopping", 0)),
        "offline": int(counts.get("offline", 0)),
        "error": int(counts.get("error", 0)),
        "total_hosts": host_total,
        "hosts_online": hosts_online,
        "running_tasks": running_tasks,
        "failed_tasks_today": failed_today,
        "passed_tasks_today": passed_today,
        "avg_cpu_percent": round(sum(cpus) / len(cpus), 1) if cpus else None,
        "avg_mem_percent": round(sum(mem_pcts) / len(mem_pcts), 1) if mem_pcts else None,
        "total_storage_used_mb": round(sum(storage), 1) if storage else None,
    }
