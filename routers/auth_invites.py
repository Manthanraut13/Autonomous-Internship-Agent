"""
routers/auth_invites.py
-----------------------
User identity (`/api/me`) and atomic invite-code redemption (`/api/invites/redeem`).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from auth.dependencies import get_current_user
from db.database import get_db
from db.models import AuditLog, InviteCode, User, UserPreference, UserProfile
from tools.auth_guard import SlidingWindowRateLimiter

router = APIRouter(prefix="/api", tags=["auth"])

# Rate limiters: max 5 failed invite attempts per 15 minutes per IP and per user
_invite_ip_limiter = SlidingWindowRateLimiter(max_failures=5, window_secs=900.0)
_invite_user_limiter = SlidingWindowRateLimiter(max_failures=5, window_secs=900.0)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RedeemInviteRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)


@router.get("/me")
def get_me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the authenticated user's status, role, and onboarding state."""
    has_profile = (
        db.query(UserProfile.user_id).filter(UserProfile.user_id == user.id).first()
        is not None
    )
    has_preferences = (
        db.query(UserPreference.user_id)
        .filter(UserPreference.user_id == user.id)
        .first()
        is not None
    )
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "status": user.status,
        "onboarding_step": user.onboarding_step,
        "has_profile": has_profile,
        "has_preferences": has_preferences,
        "privacy_accepted_at": (
            user.privacy_accepted_at.isoformat() if user.privacy_accepted_at else None
        ),
    }


@router.post("/invites/redeem")
def redeem_invite(
    payload: RedeemInviteRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Atomically redeem an invite code and activate the user's account."""
    if user.status == "banned":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended",
        )
    if user.status == "active":
        return {"status": "active", "already_active": True}

    client_ip = request.client.host if request.client else "unknown"
    user_key = str(user.id)

    if _invite_ip_limiter.locked_out(client_ip) or _invite_user_limiter.locked_out(user_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed invite attempts. Please try again later.",
        )

    code = payload.code.strip()
    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invite code cannot be blank",
        )

    now = _utcnow()
    stmt = (
        update(InviteCode)
        .where(
            InviteCode.code == code,
            InviteCode.revoked.is_(False),
            or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > now),
            or_(InviteCode.max_uses.is_(None), InviteCode.used_count < InviteCode.max_uses),
        )
        .values(used_count=InviteCode.used_count + 1)
        .returning(InviteCode.id)
    )
    row = db.execute(stmt).fetchone()

    if row is None:
        _invite_ip_limiter.record_failure(client_ip)
        _invite_user_limiter.record_failure(user_key)
        db.rollback()

        existing: Optional[InviteCode] = (
            db.query(InviteCode).filter(InviteCode.code == code).first()
        )
        if existing is None:
            detail = "Invalid invite code"
        elif existing.revoked:
            detail = "Invite code has been revoked"
        elif existing.expires_at is not None and existing.expires_at <= now:
            detail = "Invite code has expired"
        else:
            detail = "Invite code has reached its maximum uses"

        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    invite_id = row[0]
    user.status = "active"
    user.invite_id = invite_id

    db.add(
        AuditLog(
            actor_id=user.id,
            action="invite.redeem",
            target=str(invite_id),
            meta={"code": code},
        )
    )
    db.commit()

    _invite_ip_limiter.reset(client_ip)
    _invite_user_limiter.reset(user_key)

    return {"status": "active", "invite_id": str(invite_id)}
