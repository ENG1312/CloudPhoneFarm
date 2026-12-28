"""User management (admin only)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import serializers
from ..database import get_db
from ..deps import client_ip, require_admin
from ..models import User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..security import hash_password
from ..services.audit import record_audit

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _active_admins(db: Session, exclude_id: int | None = None) -> int:
    stmt = select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return int(db.scalar(stmt) or 0)


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    users = db.scalars(select(User).order_by(User.created_at)).all()
    return [serializers.user_out(u) for u in users]


@router.post("", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    if db.scalars(select(User).where(User.email == payload.email)).first() is not None:
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    user = User(email=payload.email, hashed_password=hash_password(payload.password),
                role=payload.role, is_active=True)
    db.add(user)
    db.flush()
    record_audit(db, action="user.create", user=admin, target_type="user", target_id=str(user.id),
                 detail={"email": user.email, "role": user.role}, ip=client_ip(request))
    db.commit()
    db.refresh(user)
    return serializers.user_out(user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    data = payload.model_dump(exclude_unset=True)
    losing_admin = user.role == "admin" and user.is_active and (
        data.get("role", "admin") != "admin" or data.get("is_active", True) is False)
    if losing_admin and _active_admins(db, exclude_id=user.id) == 0:
        raise HTTPException(status_code=400, detail="At least one active admin must remain")
    changed = []
    if "role" in data and data["role"] is not None:
        user.role = data["role"]
        changed.append("role")
    if "is_active" in data and data["is_active"] is not None:
        user.is_active = data["is_active"]
        changed.append("is_active")
    if "password" in data and data["password"]:
        user.hashed_password = hash_password(data["password"])
        changed.append("password")
    record_audit(db, action="user.update", user=admin, target_type="user", target_id=str(user.id),
                 detail={"fields": changed}, ip=client_ip(request))
    db.commit()
    db.refresh(user)
    return serializers.user_out(user)


@router.delete("/{user_id}")
def delete_user(user_id: int, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if user.role == "admin" and user.is_active and _active_admins(db, exclude_id=user.id) == 0:
        raise HTTPException(status_code=400, detail="At least one active admin must remain")
    record_audit(db, action="user.delete", user=admin, target_type="user", target_id=str(user.id),
                 detail={"email": user.email}, ip=client_ip(request))
    db.delete(user)
    db.commit()
    return {"ok": True, "message": "User deleted"}
