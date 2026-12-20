"""
routers/usage.py
----------------
Phase 5 user endpoints for daily AI review quota, shared budget status,
and encrypted BYO Groq API key management (`/api/usage`, `/api/keys/groq`).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from db.database import get_db
from db.models import AuditLog, User, UserApiKey
from pipeline.quota import get_usage_summary
from tools.auth_guard import SlidingWindowRateLimiter
from tools.crypto import encrypt_secret, mask_last4

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["usage", "keys"])
_key_update_limiter = SlidingWindowRateLimiter(max_failures=10, window_secs=900.0)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class GroqKeyUpsertRequest(BaseModel):
    api_key: str = Field(..., min_length=10, max_length=256)


def _validate_groq_api_key(api_key: str) -> None:
    """Validate a user's Groq API key with a lightweight GET /models call."""
    try:
        resp = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10.0,
        )
    except Exception as exc:
        logger.warning("Groq key validation request failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Groq to verify your key right now. Please try again.",
        ) from exc

    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That Groq API key was rejected. Please double-check it in Groq Console.",
        )
    if resp.status_code == 429:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Groq rate-limited the validation check. Please wait a moment and try again.",
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Groq returned HTTP {resp.status_code} during key verification.",
        )


@router.get("/usage")
def get_usage(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Return the user's daily AI review quota, usage, reset time, and BYO key status."""
    return get_usage_summary(db, user.id)


@router.put("/keys/groq")
def upsert_groq_key(
    payload: GroqKeyUpsertRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Validate, Fernet-encrypt, and store the user's BYO Groq API key."""
    if not _key_update_limiter.record_attempt(str(user.id)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many API key verification attempts. Please wait 15 minutes and try again.",
        )

    raw_key = payload.api_key.strip()
    if not raw_key.startswith("gsk_"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Groq API keys normally start with 'gsk_'. Please paste a valid Groq key.",
        )

    _validate_groq_api_key(raw_key)

    try:
        ciphertext = encrypt_secret(raw_key)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Key encryption is not configured on the server yet.",
        ) from exc

    now = _utcnow()
    last4 = mask_last4(raw_key)

    existing = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user.id, UserApiKey.provider == "groq")
        .first()
    )
    if existing is None:
        existing = UserApiKey(
            id=uuid.uuid4(),
            user_id=user.id,
            provider="groq",
            encrypted_key=ciphertext,
            last4=last4,
            validated_at=now,
        )
        db.add(existing)
    else:
        existing.encrypted_key = ciphertext
        existing.last4 = last4
        existing.validated_at = now

    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=user.id,
            action="byo_key.upsert",
            target="groq",
            meta={"last4": last4},
        )
    )
    db.commit()
    return {
        "has_byo_key": True,
        "byo_key_last4": last4,
        "byo_key_validated_at": now.isoformat(),
    }


@router.delete("/keys/groq")
def delete_groq_key(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Delete the user's stored BYO Groq API key."""
    deleted = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user.id, UserApiKey.provider == "groq")
        .delete(synchronize_session=False)
    )
    if deleted:
        db.add(
            AuditLog(
                id=uuid.uuid4(),
                actor_id=user.id,
                action="byo_key.delete",
                target="groq",
                meta={},
            )
        )
    db.commit()
    return {
        "has_byo_key": False,
        "byo_key_last4": None,
        "byo_key_validated_at": None,
    }
