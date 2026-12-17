"""
auth/dependencies.py
--------------------
FastAPI dependencies for user provisioning, invite-gate enforcement, and DB-backed RBAC.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from auth.supabase_jwt import verify_supabase_jwt
from config.settings import settings
from db.database import get_db
from db.models import User


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _admin_email_set() -> set[str]:
    raw = getattr(settings, "admin_emails", None) or []
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    return {str(e).strip().lower() for e in items if str(e).strip()}


def _extract_bearer_token(authorization: Optional[str]) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
        )
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must be 'Bearer <token>'",
        )
    return parts[1].strip()


def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate Bearer JWT and return (or auto-provision) the DB User row."""
    token = _extract_bearer_token(authorization)
    claims = verify_supabase_jwt(token)

    is_verified_admin = claims.email_verified and (claims.email in _admin_email_set())

    user = db.query(User).filter(User.id == claims.sub).first()
    if user is None:
        user = User(
            id=claims.sub,
            email=claims.email,
            name=claims.name,
            role="admin" if is_verified_admin else "user",
            status="pending",
            onboarding_step=0,
            last_seen_at=_utcnow(),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    # Promote to admin only when email is verified and allowlisted in ADMIN_EMAILS
    if is_verified_admin and user.role != "admin":
        user.role = "admin"

    if claims.name and not user.name:
        user.name = claims.name

    user.last_seen_at = _utcnow()
    db.commit()
    db.refresh(user)
    return user


def require_active_user(user: User = Depends(get_current_user)) -> User:
    """Block pending (uninvited) and banned users from protected endpoints."""
    if user.status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "invite_required", "message": "An invite code is required to activate your account."},
        )
    if user.status == "banned":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "account_banned", "message": "This account has been suspended."},
        )
    return user


def require_admin(user: User = Depends(require_active_user)) -> User:
    """Enforce DB-backed admin role (never trusts JWT claims)."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user
