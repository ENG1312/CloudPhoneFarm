"""Audit logging helper."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog, User
from ..utils import dumps


def record_audit(db: Session, *, action: str, user: User | None = None, target_type: str = "",
                 target_id: str = "", detail: dict[str, Any] | None = None, ip: str = "") -> None:
    """Add an audit entry to the session. The caller commits."""
    db.add(AuditLog(
        user_id=user.id if user is not None else None,
        user_email=user.email if user is not None else "system",
        action=action, target_type=target_type, target_id=str(target_id or ""),
        detail_json=dumps(detail or {}), ip=ip or "",
    ))
