"""Automation engine: executes validated workflows on a device via ADB or Appium/UiAutomator2."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from cpf_runtime.control import ControlError, validate_shell_command

from .. import serializers
from ..config import Settings, get_settings
from ..database import SessionLocal
from ..events import publish
from ..models import AutomationRun, Device, Workflow
from ..utils import loads, utcnow
from ..workflow_spec import WorkflowSpecError, validate_steps
from .appium import AppiumClient, AppiumError
from .errors import DeviceActionError
from .hosts import get_adapter

logger = logging.getLogger("cpf.automation")

_active: dict[str, asyncio.Task] = {}

# Global concurrency limiter: one semaphore shared by every run task, sized by
# MAX_PARALLEL_TASKS. A run waits in status "queued" until it holds a slot.
_semaphore: asyncio.Semaphore | None = None
_semaphore_limit: int | None = None


def _run_semaphore(settings: Settings) -> asyncio.Semaphore:
    global _semaphore, _semaphore_limit
    limit = max(1, int(settings.max_parallel_tasks))
    if _semaphore is None or _semaphore_limit != limit:
        _semaphore = asyncio.Semaphore(limit)
        _semaphore_limit = limit
    return _semaphore


class AutomationError(RuntimeError):
    pass


def active_run_ids() -> list[str]:
    return list(_active.keys())


def enqueue_run(db: Session, workflow: Workflow, device: Device, trigger: str = "manual") -> AutomationRun:
    """Create a queued run and start its asyncio task. Caller must be inside a running loop."""
    run = AutomationRun(id=uuid.uuid4().hex, workflow_id=workflow.id, workflow_name=workflow.name,
                        device_id=device.id, device_name=device.name, status="queued",
                        trigger=trigger, log="")
    db.add(run)
    db.commit()
    db.refresh(run)
    task = asyncio.create_task(_run_task(run.id))
    _active[run.id] = task
    task.add_done_callback(lambda _t, rid=run.id: _active.pop(rid, None))
    return run


def cancel_run(run_id: str) -> bool:
    task = _active.get(run_id)
    if task is not None and not task.done():
        task.cancel()
        return True
    return False


async def shutdown_engine() -> None:
    tasks = list(_active.values())
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    _active.clear()


class WorkflowRunner:
    def __init__(self, db: Session, device: Device, steps: list[dict[str, Any]],
                 run: AutomationRun, settings: Settings) -> None:
        self.db = db
        self.device = device
        self.steps = validate_steps(steps)
        self.run = run
        self.settings = settings
        self.log_lines: list[str] = []
        self._appium: AppiumClient | None = None

    def log(self, message: str) -> None:
        stamp = utcnow().isoformat(timespec="seconds") + "Z"
        self.log_lines.append(f"{stamp} {message}")
        self.run.log = "\n".join(self.log_lines)[:50000]
        self.db.commit()

    async def execute(self) -> None:
        adapter = get_adapter(self.db, self.device, self.settings)
        try:
            state = await adapter.get_state(self.device.adb_serial)
            if state.get("state") != "device":
                raise AutomationError(
                    f"Device '{self.device.name}' is not running (ADB state: {state.get('state')})")
            self.log(f"start workflow '{self.run.workflow_name}' on '{self.device.name}' ({len(self.steps)} steps)")
            for index, step in enumerate(self.steps, 1):
                await self._run_step(index, step, adapter)
            self.log("workflow completed successfully")
        finally:
            if self._appium is not None:
                await self._appium.quit()
                self._appium = None
            await adapter.aclose()

    async def _appium_client(self, adapter) -> AppiumClient:
        if self._appium is not None:
            return self._appium
        url = getattr(adapter, "appium_url", None)
        if not url:
            raise AutomationError(
                f"Appium is not configured for host '{getattr(adapter, 'host_name', '')}'. "
                "Set an Appium URL on the host and make sure an Appium server with UiAutomator2 is running there.")
        client = AppiumClient(url, timeout=max(self.settings.agent_timeout_seconds, 30.0))
        app_package = str(loads(self.device.config_json, {}).get("app_package") or "") or None
        try:
            await client.start_session(self.device.adb_serial, self.device.name, app_package)
        except AppiumError:
            await client.aclose()
            raise
        self._appium = client
        self.log(f"Appium UiAutomator2 session started at {url}")
        return client

    async def _run_step(self, index: int, step: dict[str, Any], adapter) -> None:
        action = step["action"]
        params = step.get("params") or {}
        retries = int(params.get("retries", 0))
        attempt = 0
        while True:
            try:
                result = await self._dispatch(action, params, adapter)
                suffix = f" -> {result}" if result else ""
                self.log(f"step {index}/{len(self.steps)} {action} ok{suffix}")
                return
            except asyncio.CancelledError:
                raise
            except (AutomationError, DeviceActionError, AppiumError) as exc:
                if attempt < retries:
                    attempt += 1
                    self.log(f"step {index} {action} failed: {exc}; retry {attempt}/{retries}")
                    await asyncio.sleep(1.0)
                    continue
                raise AutomationError(f"step {index} ({action}) failed: {exc}") from exc
            except Exception as exc:
                raise AutomationError(f"step {index} ({action}) failed: {exc}") from exc

    async def _dispatch(self, action: str, params: dict[str, Any], adapter) -> str:
        serial = self.device.adb_serial
        if action == "wait":
            await asyncio.sleep(float(params["seconds"]))
            return f"waited {params['seconds']}s"
        if action == "tap":
            r = await adapter.control(serial, "tap", {"x": params["x"], "y": params["y"]})
            return str(r.get("output", ""))
        if action == "swipe":
            r = await adapter.control(serial, "swipe", {k: params[k] for k in ("x1", "y1", "x2", "y2") if k in params} | ({"duration_ms": params["duration_ms"]} if "duration_ms" in params else {}))
            return str(r.get("output", ""))
        if action == "text":
            r = await adapter.control(serial, "text", {"text": params["text"]})
            return str(r.get("output", ""))
        if action == "key":
            r = await adapter.control(serial, "key", {"keycode": params["keycode"]})
            return str(r.get("output", ""))
        if action == "start_app":
            payload = {"package": params["package"]}
            if params.get("activity"):
                payload["activity"] = params["activity"]
            r = await adapter.control(serial, "open_app", payload)
            return str(r.get("output", ""))
        if action == "stop_app":
            r = await adapter.control(serial, "close_app", {"package": params["package"]})
            return str(r.get("output", ""))
        if action == "shell":
            try:
                cmd = validate_shell_command(str(params["command"]), self.settings.shell_allowlist)
            except ControlError as exc:
                raise AutomationError(str(exc))
            out = await adapter.shell(serial, cmd)
            return out.strip()[:300]
        if action == "screenshot":
            data = await adapter.screenshot(serial)
            return f"{len(data)} bytes PNG"
        if action in ("appium_click", "appium_type", "appium_assert_text"):
            client = await self._appium_client(adapter)
            if action == "appium_click":
                await client.click(params["using"], params["value"])
                return "clicked"
            if action == "appium_type":
                await client.type_text(params["using"], params["value"], params["text"], bool(params.get("clear", False)))
                return "text entered"
            text = str(params["text"])
            timeout_s = float(params.get("timeout_s", 10))
            deadline = time.monotonic() + timeout_s
            while True:
                source = await client.page_source()
                if text in source:
                    return "text visible in page source"
                if time.monotonic() >= deadline:
                    raise AutomationError(f"text {text!r} was not found in the page source within {timeout_s}s")
                await asyncio.sleep(0.7)
        raise AutomationError(f"Unsupported action: {action}")


async def _run_task(run_id: str) -> None:
    db = SessionLocal()
    sem: asyncio.Semaphore | None = None
    acquired = False
    try:
        # Wait for a concurrency slot while the run stays "queued".
        sem = _run_semaphore(get_settings())
        await sem.acquire()
        acquired = True
        run = db.get(AutomationRun, run_id)
        if run is None:
            return
        run.status = "running"
        run.started_at = utcnow()
        db.commit()
        await publish("run.updated", serializers.run_out(run))
        device = db.get(Device, run.device_id) if run.device_id else None
        workflow = db.get(Workflow, run.workflow_id) if run.workflow_id else None
        if device is None:
            raise AutomationError("Device no longer exists")
        if workflow is None:
            raise AutomationError("Workflow no longer exists")
        runner = WorkflowRunner(db, device, loads(workflow.steps_json, []), run, get_settings())
        await runner.execute()
        run.status = "passed"
        run.finished_at = utcnow()
        db.commit()
        await publish("run.updated", serializers.run_out(run))
    except asyncio.CancelledError:
        db.rollback()
        run = db.get(AutomationRun, run_id)
        if run is not None and run.status in ("queued", "running"):
            run.status = "cancelled"
            run.error = "Cancelled by user"
            run.finished_at = utcnow()
            run.log = ((run.log or "") + "\ncancelled by user")[:50000]
            db.commit()
            await publish("run.updated", serializers.run_out(run))
        raise
    except Exception as exc:
        logger.info("run %s failed: %s", run_id, exc)
        db.rollback()
        run = db.get(AutomationRun, run_id)
        if run is not None and run.status in ("queued", "running"):
            run.status = "failed"
            run.error = str(exc)[:2000]
            run.finished_at = utcnow()
            stamp = utcnow().isoformat(timespec="seconds") + "Z"
            run.log = ((run.log or "") + f"\n{stamp} FAILED: {exc}")[:50000]
            db.commit()
            await publish("run.updated", serializers.run_out(run))
    finally:
        if acquired and sem is not None:
            sem.release()
        db.close()
