"""In-process pub/sub hub for WebSocket live updates (device status, runs, logs)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

from .utils import iso, utcnow

logger = logging.getLogger("cpf.events")


class EventHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def broadcast(self, event: dict[str, Any]) -> None:
        data = json.dumps(event, default=str)
        dead: list[WebSocket] = []
        for websocket in list(self._clients):
            try:
                await websocket.send_text(data)
            except Exception:  # client disconnected mid-send
                dead.append(websocket)
        for websocket in dead:
            await self.disconnect(websocket)


hub = EventHub()


async def publish(event_type: str, data: dict[str, Any]) -> None:
    """Broadcast a live event to every authenticated dashboard."""
    try:
        await hub.broadcast({"type": event_type, "data": data, "ts": iso(utcnow())})
    except Exception:  # never let a notification failure break a device action
        logger.exception("failed to publish event %s", event_type)
