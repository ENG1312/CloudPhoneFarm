"""Authentication endpoints: login (JWT) and current-user lookup."""
from __future__ import annotations

import threading
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..database import get_db
from ..deps import client_ip, get_current_user
from ..models import User
from ..schemas import LoginRequest, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_password
from ..services.audit import record_audit

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_MAX_FAILURES = 8
_WINDOW_SECONDS = 300
_LOCK = threading.Lock()
_FAILURES: dict[str, list[float]] = defaultdict(list)
_DUMMY_HASH = hash_password("cloudphonefarm-timing-equaliser")


def _recent_failures(key: str, now: float) -> list[float]:
    return [t for t in _FAILURES.get(key, []) if now - t < _WINDOW_SECONDS]


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    ip = client_ip(request)
    key = f"{email}|{ip}"
    now = time.time()
    with _LOCK:
        recent = _recent_failures(key, now)
        _FAILURES[key] = recent
        if len(recent) >= _MAX_FAILURES:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in a few minutes.")
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None:
        verify_password(payload.password, _DUMMY_HASH)  # equalise timing
        ok = False
    else:
        ok = user.is_active and verify_password(payload.password, user.hashed_password)
    if not ok:
        with _LOCK:
            _FAILURES[key].append(now)
        record_audit(db, action="auth.login_failed", target_type="user", target_id=email,
                     detail={"email": email}, ip=ip)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    with _LOCK:
        _FAILURES.pop(key, None)
    record_audit(db, action="auth.login", user=user, target_type="user", target_id=str(user.id), ip=ip)
    db.commit()
    return {"access_token": create_access_token(user.id, user.role), "token_type": "bearer",
            "user": serializers.user_out(user)}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return serializers.user_out(user)
