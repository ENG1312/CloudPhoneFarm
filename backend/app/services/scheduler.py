"""Cron-based workflow scheduler loop."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from ..database import SessionLocal
from ..models import Group, Workflow
from ..utils import utcnow
from ..workflow_spec import WorkflowSpecError, next_cron_time
from .engine import enqueue_run

logger = logging.getLogger("cpf.scheduler")


def scheduler_tick() -> int:
    """Create due scheduled runs. Returns the number of runs created."""
    db = SessionLocal()
    created = 0
    try:
        now = utcnow()
        workflows = db.scalars(
            select(Workflow).where(Workflow.enabled.is_(True), Workflow.schedule_cron.is_not(None))
        ).all()
        for wf in workflows:
            try:
                if wf.next_run_at is None:
                    wf.next_run_at = next_cron_time(wf.schedule_cron or "", now)
                    continue
                if wf.next_run_at > now:
                    continue
                wf.next_run_at = next_cron_time(wf.schedule_cron or "", now)
                if wf.target_group_id is None:
                    db.commit()
                    continue
                group = db.get(Group, wf.target_group_id)
                devices = list(group.devices) if group is not None else []
                for dev in devices:
                    enqueue_run(db, wf, dev, trigger="schedule")
                    created += 1
            except WorkflowSpecError as exc:
                logger.warning("disabling workflow %s with invalid cron: %s", wf.id, exc)
                wf.enabled = False
            except Exception:
                logger.exception("scheduled run failed for workflow %s", wf.id)
        db.commit()
    finally:
        db.close()
    return created


async def scheduler_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            scheduler_tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            pass
