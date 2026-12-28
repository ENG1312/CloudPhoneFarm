"""WebSocket endpoints: live events and per-device screen streaming."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal
from ..events import hub
from ..models import Device, User
from ..security import decode_access_token
from ..services.errors import DeviceActionError
from ..services.hosts import get_adapter

logger = logging.getLogger("cpf.ws")
router = APIRouter(tags=["realtime"])


def _user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user = db.get(User, int(payload.get("sub", "0")))
    except (ValueError, TypeError):
        return None
    if user is None or not user.is_active:
        return None
    return user


@router.websocket("/api/v1/ws/events")
async def ws_events(websocket: WebSocket, token: str | None = None):
    db = SessionLocal()
    try:
        user = _user_from_token(db, token)
    finally:
        db.close()
    if user is None:
        await websocket.close(code=4401)
        return
    await hub.connect(websocket)
    try:
        while True:
            # Clients send a small ping so we can detect disconnects promptly.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.disconnect(websocket)


@router.websocket("/api/v1/ws/devices/{device_id}/screen")
async def ws_screen(websocket: WebSocket, device_id: str, token: str | None = None):
    settings = get_settings()
    db = SessionLocal()
    try:
        user = _user_from_token(db, token)
    finally:
        db.close()
    if user is None:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    try:
        while True:
            db = SessionLocal()
            try:
                device = db.get(Device, device_id)
                if device is None:
                    await websocket.send_json({"type": "error", "message": "Device not found"})
                    break
                status = device.status
                name = device.name
                if status != "running":
                    await websocket.send_json({"type": "status", "status": status,
                                               "message": f"Device '{name}' is {status}; no screen available"})
                    await asyncio.sleep(1.0)
                    continue
                try:
                    adapter = get_adapter(db, device, settings)
                except DeviceActionError as exc:
                    await websocket.send_json({"type": "error", "message": exc.detail})
                    await asyncio.sleep(1.0)
                    continue
                try:
                    png = await adapter.screenshot(device.adb_serial)
                except DeviceActionError as exc:
                    await websocket.send_json({"type": "error", "message": exc.detail})
                    await asyncio.sleep(1.0)
                    continue
                finally:
                    await adapter.aclose()
            finally:
                db.close()
            await websocket.send_bytes(png)
            await asyncio.sleep(settings.screen_stream_interval_seconds)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.info("screen stream for %s closed", device_id)
