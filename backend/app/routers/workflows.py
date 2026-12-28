"""Automation workflows: CRUD, manual execution, run history, cancellation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..database import get_db
from ..deps import client_ip, get_current_user, require_operator
from ..models import AutomationRun, Device, Group, User, Workflow
from ..schemas import (RunDetailOut, RunOut, WorkflowCreate, WorkflowOut, WorkflowRunRequest,
                       WorkflowUpdate)
from ..services.audit import record_audit
from ..services.engine import cancel_run, enqueue_run
from ..utils import dumps, loads, utcnow

router = APIRouter(tags=["automations"], prefix="/api/v1")


def _get_workflow(db: Session, workflow_id: int) -> Workflow:
    wf = db.get(Workflow, workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return wf


@router.get("/workflows", response_model=list[WorkflowOut])
def list_workflows(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    rows = db.scalars(select(Workflow).order_by(Workflow.created_at.desc())).all()
    return [serializers.workflow_out(w) for w in rows]


@router.post("/workflows", response_model=WorkflowOut, status_code=201)
def create_workflow(payload: WorkflowCreate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_operator)):
    if payload.target_group_id is not None and db.get(Group, payload.target_group_id) is None:
        raise HTTPException(status_code=400, detail="target_group_id does not exist")
    wf = Workflow(
        name=payload.name.strip(), description=payload.description or "",
        steps_json=dumps([s.model_dump() for s in payload.steps]),
        schedule_cron=payload.schedule_cron, enabled=payload.enabled,
        target_group_id=payload.target_group_id, next_run_at=None, created_by=user.id,
    )
    db.add(wf)
    db.flush()
    record_audit(db, action="workflow.create", user=user, target_type="workflow", target_id=str(wf.id),
                 detail={"name": wf.name, "steps": len(payload.steps), "schedule": wf.schedule_cron},
                 ip=client_ip(request))
    db.commit()
    db.refresh(wf)
    return serializers.workflow_out(wf)


@router.get("/workflows/{workflow_id}", response_model=WorkflowOut)
def get_workflow(workflow_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return serializers.workflow_out(_get_workflow(db, workflow_id))


@router.patch("/workflows/{workflow_id}", response_model=WorkflowOut)
def update_workflow(workflow_id: int, payload: WorkflowUpdate, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(require_operator)):
    wf = _get_workflow(db, workflow_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") is not None:
        wf.name = data["name"].strip()
    if data.get("description") is not None:
        wf.description = data["description"]
    if data.get("steps") is not None:
        wf.steps_json = dumps(data["steps"])
    if payload.clear_schedule:
        wf.schedule_cron = None
        wf.next_run_at = None
    elif data.get("schedule_cron"):
        wf.schedule_cron = data["schedule_cron"]
        wf.next_run_at = None
    if data.get("enabled") is not None:
        wf.enabled = bool(data["enabled"])
    if "target_group_id" in data:
        if data["target_group_id"] is not None and db.get(Group, data["target_group_id"]) is None:
            raise HTTPException(status_code=400, detail="target_group_id does not exist")
        wf.target_group_id = data["target_group_id"]
    record_audit(db, action="workflow.update", user=user, target_type="workflow", target_id=str(wf.id),
                 detail={"fields": list(data.keys())}, ip=client_ip(request))
    db.commit()
    db.refresh(wf)
    return serializers.workflow_out(wf)


@router.delete("/workflows/{workflow_id}")
def delete_workflow(workflow_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_operator)):
    wf = _get_workflow(db, workflow_id)
    record_audit(db, action="workflow.delete", user=user, target_type="workflow", target_id=str(wf.id),
                 detail={"name": wf.name}, ip=client_ip(request))
    db.delete(wf)
    db.commit()
    return {"ok": True, "message": "Workflow deleted"}


@router.post("/workflows/{workflow_id}/run", response_model=list[RunOut])
async def run_workflow(workflow_id: int, payload: WorkflowRunRequest, request: Request,
                       db: Session = Depends(get_db), user: User = Depends(require_operator)):
    wf = _get_workflow(db, workflow_id)
    if not wf.enabled:
        raise HTTPException(status_code=409, detail="Workflow is disabled")
    device_ids: list[str] = []
    if payload.device_ids:
        device_ids = list(dict.fromkeys(payload.device_ids))
    elif payload.group_id is not None:
        group = db.get(Group, payload.group_id)
        if group is None:
            raise HTTPException(status_code=404, detail="Group not found")
        device_ids = [d.id for d in group.devices]
    if not device_ids:
        raise HTTPException(status_code=400, detail="Select at least one device or a non-empty group")
    devices = list(db.scalars(select(Device).where(Device.id.in_(device_ids))).all())
    found = {d.id for d in devices}
    missing = [i for i in device_ids if i not in found]
    if missing:
        raise HTTPException(status_code=400, detail=f"Unknown device ids: {', '.join(missing)}")
    runs = [enqueue_run(db, wf, device, trigger="manual") for device in devices]
    record_audit(db, action="workflow.run", user=user, target_type="workflow", target_id=str(wf.id),
                 detail={"devices": [d.id for d in devices], "runs": len(runs)}, ip=client_ip(request))
    db.commit()
    return [serializers.run_out(r) for r in runs]


@router.get("/runs", response_model=list[RunOut])
def list_runs(workflow_id: int | None = Query(default=None), device_id: str | None = Query(default=None),
              status: str | None = Query(default=None), limit: int = Query(default=50, ge=1, le=200),
              db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    stmt = select(AutomationRun).order_by(AutomationRun.created_at.desc()).limit(limit)
    if workflow_id is not None:
        stmt = stmt.where(AutomationRun.workflow_id == workflow_id)
    if device_id is not None:
        stmt = stmt.where(AutomationRun.device_id == device_id)
    if status is not None:
        stmt = stmt.where(AutomationRun.status == status)
    rows = db.scalars(stmt).all()
    return [serializers.run_out(r) for r in rows]


@router.get("/runs/{run_id}", response_model=RunDetailOut)
def get_run(run_id: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    run = db.get(AutomationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return serializers.run_out(run, include_log=True)


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
async def cancel_run_endpoint(run_id: str, db: Session = Depends(get_db),
                              _user: User = Depends(require_operator)):
    run = db.get(AutomationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status in ("passed", "failed", "cancelled"):
        raise HTTPException(status_code=409, detail=f"Run is already {run.status}")
    if not cancel_run(run_id):
        # Queued run without an active task: mark it cancelled directly.
        run.status = "cancelled"
        run.error = "Cancelled by user"
        run.finished_at = utcnow()
        db.commit()
    return serializers.run_out(run)
