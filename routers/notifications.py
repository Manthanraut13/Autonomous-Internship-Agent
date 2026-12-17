"""
routers/notifications.py
------------------------
Per-user notification inbox, single mark-read, and mark-all-read endpoints.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from db.database import get_db
from db.models import Notification, User

router = APIRouter(prefix="/api", tags=["notifications"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _serialize_notification(notif: Notification) -> Dict[str, Any]:
    return {
        "id": str(notif.id),
        "user_id": str(notif.user_id),
        "run_id": str(notif.run_id) if notif.run_id else None,
        "type": notif.type,
        "channel": notif.channel,
        "payload": dict(notif.payload or {}),
        "sent_at": notif.sent_at.isoformat() if notif.sent_at else _utcnow().isoformat(),
        "read_at": notif.read_at.isoformat() if notif.read_at else None,
        "clicked_at": notif.clicked_at.isoformat() if notif.clicked_at else None,
        "status": notif.status,
        "error": notif.error,
    }


@router.get("/notifications")
def list_notifications(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    unread_only: bool = Query(default=False),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """List current user's notifications newest-first with unread count."""
    base = db.query(Notification).filter(Notification.user_id == user.id)
    unread_count = base.filter(Notification.read_at.is_(None)).count()
    filtered = base.filter(Notification.read_at.is_(None)) if unread_only else base

    total = filtered.count()
    rows = filtered.order_by(Notification.sent_at.desc()).offset(offset).limit(limit).all()

    return {
        "items": [_serialize_notification(n) for n in rows],
        "total": total,
        "unread_count": unread_count,
    }


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Mark a single notification as read (404 if missing or owned by another user)."""
    try:
        notif_uuid = uuid.UUID(notification_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found") from exc

    notif = (
        db.query(Notification)
        .filter(Notification.id == notif_uuid, Notification.user_id == user.id)
        .first()
    )
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")

    if notif.read_at is None:
        notif.read_at = _utcnow()
        db.commit()
        db.refresh(notif)

    return {
        "id": str(notif.id),
        "read_at": notif.read_at.isoformat(),
    }


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Mark all unread notifications for the current user as read."""
    now = _utcnow()
    updated = (
        db.query(Notification)
        .filter(Notification.user_id == user.id, Notification.read_at.is_(None))
        .update({Notification.read_at: now}, synchronize_session=False)
    )
    db.commit()
    return {"updated": int(updated)}
