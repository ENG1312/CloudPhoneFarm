"""Device groups: CRUD and group-wide actions."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import serializers
from ..database import get_db
from ..deps import client_ip, get_current_user, require_operator
from ..models import Device, Group, User
from ..schemas import ActionResult, ActionRequest, GroupCreate, GroupOut, GroupUpdate
from ..services import devices as svc
from ..services.audit import record_audit
from ..services.errors import DeviceActionError

router = APIRouter(prefix="/api/v1/groups", tags=["groups"])


def _load_group(db: Session, group_id: int) -> Group:
    group = db.scalars(select(Group).options(selectinload(Group.devices)).where(Group.id == group_id)).first()
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


def _resolve_devices(db: Session, ids: list[str]) -> list[Device]:
    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        return []
    devices = list(db.scalars(select(Device).where(Device.id.in_(unique_ids))).all())
    found = {d.id for d in devices}
    missing = [i for i in unique_ids if i not in found]
    if missing:
        raise HTTPException(status_code=400, detail=f"Unknown device ids: {', '.join(missing)}")
    return devices


@router.get("", response_model=list[GroupOut])
def list_groups(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    groups = db.scalars(select(Group).options(selectinload(Group.devices)).order_by(Group.name)).all()
    return [serializers.group_out(g) for g in groups]


@router.post("", response_model=GroupOut, status_code=201)
def create_group(payload: GroupCreate, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_operator)):
    name = payload.name.strip()
    if db.scalars(select(Group).where(Group.name == name)).first() is not None:
        raise HTTPException(status_code=409, detail="A group with this name already exists")
    group = Group(name=name, description=payload.description.strip())
    group.devices = _resolve_devices(db, payload.device_ids)
    db.add(group)
    db.flush()
    record_audit(db, action="group.create", user=user, target_type="group", target_id=str(group.id),
                 detail={"name": name, "device_count": len(group.devices)}, ip=client_ip(request))
    db.commit()
    db.refresh(group)
    return serializers.group_out(_load_group(db, group.id))


@router.patch("/{group_id}", response_model=GroupOut)
def update_group(group_id: int, payload: GroupUpdate, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_operator)):
    group = _load_group(db, group_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") is not None:
        name = data["name"].strip()
        clash = db.scalars(select(Group).where(Group.name == name, Group.id != group.id)).first()
        if clash is not None:
            raise HTTPException(status_code=409, detail="A group with this name already exists")
        group.name = name
    if data.get("description") is not None:
        group.description = data["description"].strip()
    if "device_ids" in data and data["device_ids"] is not None:
        group.devices = _resolve_devices(db, data["device_ids"])
    record_audit(db, action="group.update", user=user, target_type="group", target_id=str(group.id),
                 detail={"fields": list(data.keys())}, ip=client_ip(request))
    db.commit()
    return serializers.group_out(_load_group(db, group.id))


@router.delete("/{group_id}")
def delete_group(group_id: int, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_operator)):
    group = _load_group(db, group_id)
    record_audit(db, action="group.delete", user=user, target_type="group", target_id=str(group.id),
                 detail={"name": group.name}, ip=client_ip(request))
    db.delete(group)
    db.commit()
    return {"ok": True, "message": "Group deleted"}


async def _apply(db: Session, device: Device, action: str) -> dict:
    if action == "start":
        return await svc.start_device(db, device)
    if action == "stop":
        return await svc.stop_device(db, device)
    if action == "restart":
        return await svc.restart_device(db, device)
    if action == "delete":
        return await svc.delete_device(db, device)
    raise HTTPException(status_code=400, detail=f"Unknown action: {action}")


@router.post("/{group_id}/action", response_model=ActionResult)
async def group_action(group_id: int, payload: ActionRequest, request: Request,
                       db: Session = Depends(get_db), user: User = Depends(require_operator)):
    group = _load_group(db, group_id)
    device_ids = [d.id for d in group.devices]
    results: list[dict] = []
    ok_count = 0
    for device_id in device_ids:
        device = db.get(Device, device_id)
        if device is None:
            continue
        name = device.name
        try:
            res = await _apply(db, device, payload.action)
            ok = bool(res.get("ok", True))
            results.append({"device_id": device_id, "name": name, "ok": ok, "message": res.get("message", "")})
            if ok:
                ok_count += 1
            record_audit(db, action=f"device.{payload.action}", user=user, target_type="device",
                         target_id=device_id, detail={"group_id": group_id, "name": name, "ok": ok},
                         ip=client_ip(request))
            db.commit()
        except (DeviceActionError, HTTPException) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else exc.detail
            results.append({"device_id": device_id, "name": name, "ok": False, "message": str(detail)})
            db.rollback()
    total = len(device_ids)
    return {"ok": ok_count == total, "message": f"{ok_count}/{total} succeeded", "results": results}
