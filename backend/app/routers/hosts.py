"""Emulator host (agent) registration and health checks."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import serializers
from ..config import get_settings
from ..database import get_db
from ..deps import client_ip, get_current_user, require_admin, require_operator
from ..events import publish
from ..models import Device, Host, User
from ..schemas import HostCreate, HostOut, HostUpdate
from ..services.audit import record_audit
from ..services.errors import DeviceActionError
from ..services.hosts import adapter_for_host
from ..utils import dumps, utcnow

router = APIRouter(prefix="/api/v1/hosts", tags=["hosts"])


def _counts(db: Session) -> dict[int, int]:
    rows = db.execute(select(Device.host_id, func.count()).group_by(Device.host_id)).all()
    return {int(host_id): int(count) for host_id, count in rows if host_id is not None}


@router.get("", response_model=list[HostOut])
def list_hosts(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    counts = _counts(db)
    hosts = db.scalars(select(Host).order_by(Host.id)).all()
    return [serializers.host_out(h, counts.get(h.id, 0)) for h in hosts]


@router.post("", response_model=HostOut, status_code=201)
async def create_host(payload: HostCreate, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    if db.scalars(select(Host).where(Host.name == payload.name)).first() is not None:
        raise HTTPException(status_code=409, detail="A host with this name already exists")
    host = Host(name=payload.name, base_url=payload.base_url, token=payload.token,
                appium_url=payload.appium_url, status="unknown", info_json="{}")
    db.add(host)
    db.flush()
    record_audit(db, action="host.create", user=admin, target_type="host", target_id=str(host.id),
                 detail={"name": host.name, "base_url": host.base_url}, ip=client_ip(request))
    db.commit()
    db.refresh(host)

    settings = get_settings()
    adapter = adapter_for_host(host, settings)
    try:
        info = await adapter.health()
        host.status = "online"
        host.last_seen = utcnow()
        host.info_json = dumps(info)
    except Exception as exc:
        host.status = "offline"
        host.info_json = dumps({"error": str(exc)[:300]})
    finally:
        await adapter.aclose()
    db.commit()
    await publish("host.updated", serializers.host_out(host, 0))
    return serializers.host_out(host, 0)


@router.patch("/{host_id}", response_model=HostOut)
def update_host(host_id: int, payload: HostUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="Host not found")
    data = payload.model_dump(exclude_unset=True)
    if "appium_url" in data:
        host.appium_url = data["appium_url"]
    record_audit(db, action="host.update", user=admin, target_type="host", target_id=str(host.id),
                 detail={"fields": list(data.keys())}, ip=client_ip(request))
    db.commit()
    counts = _counts(db)
    return serializers.host_out(host, counts.get(host.id, 0))


@router.delete("/{host_id}")
def delete_host(host_id: int, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="Host not found")
    if _counts(db).get(host.id, 0) > 0:
        raise HTTPException(status_code=409, detail="Delete or move the host's devices first")
    record_audit(db, action="host.delete", user=admin, target_type="host", target_id=str(host.id),
                 detail={"name": host.name}, ip=client_ip(request))
    db.delete(host)
    db.commit()
    return {"ok": True, "message": "Host deleted"}


@router.post("/{host_id}/check")
async def check_host(host_id: int, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="Host not found")
    adapter = adapter_for_host(host, get_settings())
    ok = False
    try:
        info = await adapter.health()
        host.status = "online"
        host.last_seen = utcnow()
        host.info_json = dumps(info)
        ok = True
    except Exception as exc:
        host.status = "offline"
        host.info_json = dumps({"error": str(exc)[:300]})
    finally:
        await adapter.aclose()
    db.commit()
    await publish("host.updated", serializers.host_out(host))
    return {"ok": ok, "info": serializers.host_out(host)["info"], "status": host.status}


@router.get("/{host_id}/devices/discover")
async def discover_host_devices(host_id: int, db: Session = Depends(get_db),
                                _user: User = Depends(require_operator)):
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="Host not found")
    adapter = adapter_for_host(host, get_settings())
    try:
        found = await adapter.list_devices()
    except DeviceActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    finally:
        await adapter.aclose()
    managed = {d.adb_serial for d in db.scalars(select(Device).where(Device.host_id == host.id))}
    devices = [{"serial": d.get("serial"), "state": d.get("state"), "details": d.get("details", {}),
                "managed": d.get("serial") in managed} for d in found]
    return {"host_id": host.id, "devices": devices}
