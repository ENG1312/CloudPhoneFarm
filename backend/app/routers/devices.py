"""Device management, lifecycle actions, remote control and telemetry endpoints."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..database import get_db
from ..deps import client_ip, get_current_user, require_operator
from ..models import AutomationRun, Device, DeviceMetric, User
from ..schemas import (ActionResult, ActionRequest, BulkActionRequest, ControlRequest, DeviceCreate,
                       DeviceOut, DeviceUpdate, MetricOut, RunOut, ShellRequest)
from ..services import devices as svc
from ..services.audit import record_audit
from ..services.errors import DeviceActionError
from ..utils import utcnow

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


def _get_device(db: Session, device_id: str) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


@router.get("", response_model=list[DeviceOut])
def list_devices(status: str | None = Query(default=None), host_id: int | None = Query(default=None),
                 search: str | None = Query(default=None, max_length=100),
                 db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    stmt = select(Device).order_by(Device.created_at)
    if status:
        stmt = stmt.where(Device.status == status)
    if host_id is not None:
        stmt = stmt.where(Device.host_id == host_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Device.name.ilike(like) | Device.adb_serial.ilike(like))
    return [serializers.device_out(d) for d in db.scalars(stmt).all()]


@router.post("", response_model=DeviceOut, status_code=201)
async def create_device(payload: DeviceCreate, request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_operator)):
    try:
        device = await svc.create_device(db, payload)
    except DeviceActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    record_audit(db, action="device.create", user=user, target_type="device", target_id=device.id,
                 detail={"name": device.name, "engine": device.engine, "serial": device.adb_serial,
                         "host_id": device.host_id}, ip=client_ip(request))
    db.commit()
    return serializers.device_out(device)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return serializers.device_out(_get_device(db, device_id))


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(device_id: str, payload: DeviceUpdate, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_operator)):
    device = _get_device(db, device_id)
    if payload.name is not None:
        device.name = payload.name.strip()
    record_audit(db, action="device.update", user=user, target_type="device", target_id=device.id,
                 detail={"name": device.name}, ip=client_ip(request))
    db.commit()
    return serializers.device_out(device)


async def _do_action(db: Session, device: Device, action: str) -> dict:
    if action == "start":
        return await svc.start_device(db, device)
    if action == "stop":
        return await svc.stop_device(db, device)
    if action == "restart":
        return await svc.restart_device(db, device)
    if action == "delete":
        return await svc.delete_device(db, device)
    raise HTTPException(status_code=400, detail=f"Unknown action: {action}")


@router.post("/bulk", response_model=ActionResult)
async def bulk_action(payload: BulkActionRequest, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_operator)):
    results: list[dict] = []
    ok_count = 0
    for device_id in payload.device_ids:
        device = db.get(Device, device_id)
        if device is None:
            results.append({"device_id": device_id, "name": None, "ok": False, "message": "Device not found"})
            continue
        name = device.name
        try:
            res = await _do_action(db, device, payload.action)
            ok = bool(res.get("ok", True))
            results.append({"device_id": device_id, "name": name, "ok": ok, "message": res.get("message", "")})
            if ok:
                ok_count += 1
            record_audit(db, action=f"device.{payload.action}", user=user, target_type="device",
                         target_id=device_id, detail={"bulk": True, "name": name, "ok": ok},
                         ip=client_ip(request))
            db.commit()
        except (DeviceActionError, HTTPException) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else exc.detail
            results.append({"device_id": device_id, "name": name, "ok": False, "message": str(detail)})
            db.rollback()
    return {"ok": ok_count == len(payload.device_ids),
            "message": f"{ok_count}/{len(payload.device_ids)} succeeded",
            "results": results}


@router.post("/{device_id}/action", response_model=ActionResult)
async def device_action(device_id: str, payload: ActionRequest, request: Request,
                        db: Session = Depends(get_db), user: User = Depends(require_operator)):
    device = _get_device(db, device_id)
    name = device.name
    try:
        res = await _do_action(db, device, payload.action)
    except DeviceActionError as exc:
        record_audit(db, action=f"device.{payload.action}", user=user, target_type="device",
                     target_id=device_id, detail={"name": name, "ok": False, "error": exc.detail},
                     ip=client_ip(request))
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    record_audit(db, action=f"device.{payload.action}", user=user, target_type="device",
                 target_id=device_id, detail={"name": name, "ok": True}, ip=client_ip(request))
    db.commit()
    return {"ok": True, "message": str(res.get("message", ""))}


@router.post("/{device_id}/control")
async def control_device(device_id: str, payload: ControlRequest, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(require_operator)):
    device = _get_device(db, device_id)
    try:
        result = await svc.control_device(db, device, payload.type, payload.params)
    except DeviceActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    safe_params = {k: ("[redacted]" if k == "text" else v) for k, v in payload.params.items()}
    record_audit(db, action="device.control", user=user, target_type="device", target_id=device_id,
                 detail={"type": payload.type, "params": safe_params}, ip=client_ip(request))
    db.commit()
    return {"ok": True, "output": result.get("output", "")}


@router.post("/{device_id}/shell")
async def shell_device(device_id: str, payload: ShellRequest, request: Request,
                       db: Session = Depends(get_db), user: User = Depends(require_operator)):
    device = _get_device(db, device_id)
    try:
        output = await svc.shell_device(db, device, payload.command)
    except DeviceActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    record_audit(db, action="device.shell", user=user, target_type="device", target_id=device_id,
                 detail={"command": payload.command}, ip=client_ip(request))
    db.commit()
    return {"ok": True, "output": output}


@router.get("/{device_id}/screenshot")
async def screenshot(device_id: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    device = _get_device(db, device_id)
    try:
        png = await svc.screenshot_device(db, device)
    except DeviceActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "no-store, max-age=0"})


@router.get("/{device_id}/metrics", response_model=list[MetricOut])
def metrics_history(device_id: str, hours: int = Query(default=1, ge=1, le=168),
                    limit: int = Query(default=500, ge=1, le=5000),
                    db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_device(db, device_id)
    since = utcnow() - timedelta(hours=hours)
    rows = db.scalars(select(DeviceMetric).where(DeviceMetric.device_id == device_id,
                                                 DeviceMetric.ts >= since)
                      .order_by(DeviceMetric.ts.desc()).limit(limit)).all()
    return [serializers.metric_out(m) for m in reversed(rows)]


@router.get("/{device_id}/metrics/latest", response_model=MetricOut | None)
def metrics_latest(device_id: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_device(db, device_id)
    row = db.scalars(select(DeviceMetric).where(DeviceMetric.device_id == device_id)
                     .order_by(DeviceMetric.ts.desc()).limit(1)).first()
    return serializers.metric_out(row) if row is not None else None


@router.get("/{device_id}/runs", response_model=list[RunOut])
def device_runs(device_id: str, limit: int = Query(default=25, ge=1, le=200),
                db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    _get_device(db, device_id)
    rows = db.scalars(select(AutomationRun).where(AutomationRun.device_id == device_id)
                      .order_by(AutomationRun.created_at.desc()).limit(limit)).all()
    return [serializers.run_out(r) for r in rows]
