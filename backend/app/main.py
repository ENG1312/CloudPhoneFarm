"""CloudPhoneFarm control plane entrypoint."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from . import __version__
from .config import get_settings
from .database import SessionLocal, init_db
from .models import User
from .routers import (audit, auth, dashboard, devices, groups, hosts, users, workflows, ws)
from .security import hash_password
from .services.engine import shutdown_engine
from .services.poller import health_loop, metrics_loop, state_loop
from .services.scheduler import scheduler_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("cpf.main")

settings = get_settings()


def bootstrap_admin() -> None:
    """Create the initial admin account on first start when no users exist."""
    email = (settings.initial_admin_email or "").strip().lower()
    password = settings.initial_admin_password or ""
    if not email or not password:
        return
    if len(password) < 8:
        logger.warning("INITIAL_ADMIN_PASSWORD is shorter than 8 characters; initial admin not created")
        return
    db = SessionLocal()
    try:
        user_count = int(db.scalar(select(func.count()).select_from(User)) or 0)
        if user_count == 0:
            db.add(User(email=email, hashed_password=hash_password(password), role="admin", is_active=True))
            db.commit()
            logger.info("Created initial admin account %s", email)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    bootstrap_admin()
    stop = asyncio.Event()
    tasks = [
        asyncio.create_task(state_loop(stop), name="cpf-state-loop"),
        asyncio.create_task(metrics_loop(stop), name="cpf-metrics-loop"),
        asyncio.create_task(health_loop(stop), name="cpf-health-loop"),
        asyncio.create_task(scheduler_loop(stop), name="cpf-scheduler-loop"),
    ]
    app.state.stop_event = stop
    app.state.background_tasks = tasks
    logger.info("CloudPhoneFarm %s started (environment=%s, local_runtime=%s)",
                __version__, settings.environment, settings.local_runtime_enabled)
    try:
        yield
    finally:
        stop.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await shutdown_engine()


app = FastAPI(
    title="CloudPhoneFarm API",
    version=__version__,
    description="Self-hosted control plane for a cloud-based virtual Android device farm.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.get("/api/v1/health", tags=["system"])
def health():
    return {"status": "ok", "app": "CloudPhoneFarm", "version": __version__}


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(hosts.router)
app.include_router(devices.router)
app.include_router(groups.router)
app.include_router(workflows.router)
app.include_router(dashboard.router)
app.include_router(audit.router)
app.include_router(ws.router)
