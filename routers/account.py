"""
routers/account.py
------------------
Account pause/resume, GDPR JSON data export (never exposing encrypted_key),
and permanent account deletion (anonymizing LlmUsage, deleting user rows,
and invoking Supabase Auth Admin delete when configured).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from config.settings import settings
from db.database import get_db
from db.models import (
    AuditLog,
    CompanySuggestion,
    InviteCode,
    Job,
    LlmUsage,
    Notification,
    User,
    UserApiKey,
    UserJobMatch,
    UserPreference,
    UserProfile,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["account"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PauseAccountRequest(BaseModel):
    paused: Optional[bool] = None


class DeleteAccountRequest(BaseModel):
    confirm: Optional[str] = None


@router.post("/account/pause")
def pause_or_resume_account(
    payload: Optional[PauseAccountRequest] = Body(default=None),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Toggle or explicitly set account status between 'paused' and 'active'."""
    if payload is not None and payload.paused is not None:
        new_status = "paused" if payload.paused else "active"
    else:
        new_status = "active" if user.status == "paused" else "paused"

    user.status = new_status
    db.add(
        AuditLog(
            actor_id=user.id,
            action=f"account.{new_status}",
            target=str(user.id),
            meta={"status": new_status},
        )
    )
    db.commit()
    db.refresh(user)
    return {"status": user.status}


@router.get("/account/export")
def export_account_data(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Export all user-owned data as a downloadable JSON attachment (never exposing encrypted_key)."""
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    matches = (
        db.query(UserJobMatch, Job)
        .join(Job, Job.id == UserJobMatch.job_id)
        .filter(UserJobMatch.user_id == user.id)
        .order_by(UserJobMatch.created_at.desc())
        .all()
    )
    notifications = (
        db.query(Notification)
        .filter(Notification.user_id == user.id)
        .order_by(Notification.sent_at.desc())
        .all()
    )
    suggestions = (
        db.query(CompanySuggestion)
        .filter(CompanySuggestion.user_id == user.id)
        .order_by(CompanySuggestion.created_at.desc())
        .all()
    )
    usage_rows = (
        db.query(LlmUsage)
        .filter(LlmUsage.user_id == user.id)
        .order_by(LlmUsage.date.desc())
        .all()
    )
    api_keys = db.query(UserApiKey).filter(UserApiKey.user_id == user.id).all()

    export_payload = {
        "exported_at": _utcnow().isoformat(),
        "user": {
            "id": str(user.id),
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "status": user.status,
            "onboarding_step": user.onboarding_step,
            "privacy_accepted_at": user.privacy_accepted_at.isoformat() if user.privacy_accepted_at else None,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "last_seen_at": user.last_seen_at.isoformat() if user.last_seen_at else None,
        },
        "profile": (
            {
                "headline": profile.headline,
                "skills": list(profile.skills or []),
                "education": list(profile.education or []),
                "experience": list(profile.experience or []),
                "experience_level": profile.experience_level,
                "resume_hash": profile.resume_hash,
                "profile_digest": profile.profile_digest,
                "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
            }
            if profile is not None
            else None
        ),
        "preferences": (
            {
                "job_types": list(pref.job_types or []),
                "target_roles": list(pref.target_roles or []),
                "fields": list(pref.fields or []),
                "include_keywords": list(pref.include_keywords or []),
                "exclude_keywords": list(pref.exclude_keywords or []),
                "exclude_companies": list(pref.exclude_companies or []),
                "locations": list(pref.locations or []),
                "remote_mode": pref.remote_mode,
                "min_stipend": pref.min_stipend,
                "max_age_days": pref.max_age_days,
                "min_quick_score": pref.min_quick_score,
                "enabled_sources": list(pref.enabled_sources or []),
                "watchlist_company_ids": list(pref.watchlist_company_ids or []),
                "muted_company_ids": list(pref.muted_company_ids or []),
                "digest_mode": pref.digest_mode,
                "updated_at": pref.updated_at.isoformat() if pref.updated_at else None,
            }
            if pref is not None
            else None
        ),
        "matches": [
            {
                "id": str(m.id),
                "job_id": str(m.job_id),
                "job_title": j.title,
                "company": j.company,
                "canonical_url": j.canonical_url,
                "quick_score": float(m.quick_score or 0.0),
                "ai_score": float(m.ai_score) if m.ai_score is not None else None,
                "ai_reasoning": m.ai_reasoning,
                "key_matches": list(m.key_matches or []),
                "status": m.status,
                "seen_at": m.seen_at.isoformat() if m.seen_at else None,
                "notified_at": m.notified_at.isoformat() if m.notified_at else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m, j in matches
        ],
        "notifications": [
            {
                "id": str(n.id),
                "run_id": str(n.run_id) if n.run_id else None,
                "type": n.type,
                "channel": n.channel,
                "payload": dict(n.payload or {}),
                "sent_at": n.sent_at.isoformat() if n.sent_at else None,
                "read_at": n.read_at.isoformat() if n.read_at else None,
                "clicked_at": n.clicked_at.isoformat() if n.clicked_at else None,
                "status": n.status,
            }
            for n in notifications
        ],
        "company_suggestions": [
            {
                "id": str(s.id),
                "name_or_url": s.name_or_url,
                "status": s.status,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in suggestions
        ],
        "llm_usage": [
            {
                "id": str(u.id),
                "date": u.date.isoformat() if u.date else None,
                "model": u.model,
                "key_source": u.key_source,
                "calls": int(u.calls or 0),
                "tokens_in": int(u.tokens_in or 0),
                "tokens_out": int(u.tokens_out or 0),
            }
            for u in usage_rows
        ],
        # Whitelist metadata ONLY; encrypted_key is NEVER exposed.
        "api_keys": [
            {
                "provider": k.provider,
                "last4": k.last4,
                "validated_at": k.validated_at.isoformat() if k.validated_at else None,
            }
            for k in api_keys
        ],
    }

    return JSONResponse(
        content=export_payload,
        headers={"Content-Disposition": 'attachment; filename="internship-agent-export.json"'},
    )


@router.delete("/account")
def delete_account(
    payload: Optional[DeleteAccountRequest] = Body(default=None),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Permanently delete user data, anonymize LlmUsage, and delete Supabase Auth user if configured."""
    _ = payload  # Optional confirmation payload accepted without breaking empty DELETE body
    user_id = user.id
    user_id_str = str(user_id)

    # 1. Anonymize LlmUsage (retain token accounting without user_id PII)
    db.query(LlmUsage).filter(LlmUsage.user_id == user_id).update(
        {LlmUsage.user_id: None}, synchronize_session=False
    )

    # 2. Nullify nullable SET NULL foreign keys referencing users.id
    db.query(InviteCode).filter(InviteCode.created_by == user_id).update(
        {InviteCode.created_by: None}, synchronize_session=False
    )
    db.query(AuditLog).filter(AuditLog.actor_id == user_id).update(
        {AuditLog.actor_id: None}, synchronize_session=False
    )
    db.query(CompanySuggestion).filter(CompanySuggestion.reviewed_by == user_id).update(
        {CompanySuggestion.reviewed_by: None}, synchronize_session=False
    )

    # 3. Explicitly delete user-owned child rows (portable across SQLite & Postgres)
    db.query(UserJobMatch).filter(UserJobMatch.user_id == user_id).delete(synchronize_session=False)
    db.query(Notification).filter(Notification.user_id == user_id).delete(synchronize_session=False)
    db.query(UserApiKey).filter(UserApiKey.user_id == user_id).delete(synchronize_session=False)
    db.query(CompanySuggestion).filter(CompanySuggestion.user_id == user_id).delete(synchronize_session=False)
    db.query(UserProfile).filter(UserProfile.user_id == user_id).delete(synchronize_session=False)
    db.query(UserPreference).filter(UserPreference.user_id == user_id).delete(synchronize_session=False)

    # 4. Delete User row and commit
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()

    # 5. Delete Supabase Auth user if service role key + URL are configured
    supabase_url = (settings.supabase_url or "").strip()
    service_key = (settings.supabase_service_role_key or "").strip()
    if supabase_url and service_key:
        admin_url = f"{supabase_url.rstrip('/')}/auth/v1/admin/users/{user_id_str}"
        try:
            resp = httpx.delete(
                admin_url,
                headers={
                    "apikey": service_key,
                    "Authorization": f"Bearer {service_key}",
                },
                timeout=10.0,
            )
            if resp.status_code not in (200, 204, 404):
                logger.warning(
                    "Supabase auth admin delete returned HTTP %s for user %s",
                    resp.status_code,
                    user_id_str,
                )
        except Exception as exc:
            logger.warning("Supabase auth admin delete failed for user %s: %s", user_id_str, type(exc).__name__)

    return {"deleted": True}
