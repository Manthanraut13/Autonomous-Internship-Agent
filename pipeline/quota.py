"""
pipeline/quota.py
-----------------
Phase 5 quota & global token budget governor (§2.2, §6).

- Dynamic per-user daily AI quota:
    quota = min(max_cap, floor(0.8 * tokens_left_today / (active_users * tokens_per_review)))
- Stops shared-key AI reviews at 80% of the daily token limit so a 20% reserve
  remains for profile parsing and retries.
- Users with a validated BYO Groq key bypass the shared token budget.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from config.settings import settings
from db.models import LlmUsage, User, UserApiKey

SHARED_BUDGET_CAP_RATIO = 0.80


def ist_today():
    """Return the current calendar date in IST (UTC+05:30)."""
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).date()


def next_ist_midnight_iso() -> str:
    """Return the next 12:00 AM IST reset timestamp in ISO-8601 format."""
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    next_midnight = (now_ist + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return next_midnight.isoformat()


def compute_dynamic_daily_quota(
    tokens_left_today: int,
    active_users_count: int,
    *,
    tokens_per_review: Optional[int] = None,
    max_cap: Optional[int] = None,
) -> int:
    """Compute per-user daily AI review quota from remaining shared tokens."""
    if tokens_left_today <= 0:
        return 0
    users = max(1, int(active_users_count or 1))
    tpr = max(1, int(tokens_per_review or settings.tokens_per_review_est or 900))
    cap = max(1, int(max_cap or settings.max_daily_ai_reviews_per_user or 20))
    raw = math.floor((SHARED_BUDGET_CAP_RATIO * float(tokens_left_today)) / float(users * tpr))
    return max(0, min(cap, int(raw)))


def get_shared_tokens_used_today(
    db: Session,
    date_ist=None,
    *,
    model: Optional[str] = None,
) -> int:
    """Return total shared-key tokens (in + out) consumed on `date_ist`."""
    target_date = date_ist or ist_today()
    q = db.query(
        func.coalesce(func.sum(LlmUsage.tokens_in + LlmUsage.tokens_out), 0)
    ).filter(
        LlmUsage.date == target_date,
        LlmUsage.key_source == "shared",
    )
    if model:
        q = q.filter(LlmUsage.model == model)
    return int(q.scalar() or 0)


def get_user_reviews_used_today(
    db: Session,
    user_id: uuid.UUID,
    date_ist=None,
) -> int:
    """Return number of AI review calls recorded for `user_id` on `date_ist`."""
    target_date = date_ist or ist_today()
    total = (
        db.query(func.coalesce(func.sum(LlmUsage.calls), 0))
        .filter(LlmUsage.user_id == user_id, LlmUsage.date == target_date)
        .scalar()
    )
    return int(total or 0)


def can_use_shared_budget(
    db: Session,
    date_ist=None,
    *,
    daily_limit: Optional[int] = None,
    model: Optional[str] = None,
) -> bool:
    """Return True if shared-key token usage is strictly below 80% of daily limit."""
    limit = int(daily_limit if daily_limit is not None else settings.groq_daily_token_limit)
    if limit <= 0:
        return False
    used = get_shared_tokens_used_today(db, date_ist=date_ist, model=model)
    return used < int(limit * SHARED_BUDGET_CAP_RATIO)


def get_usage_summary(db: Session, user_id: uuid.UUID) -> Dict[str, Any]:
    """Build the `/api/usage` response payload for a user."""
    today = ist_today()
    daily_limit = int(settings.groq_daily_token_limit or 200_000)
    shared_used = get_shared_tokens_used_today(db, date_ist=today)
    tokens_left = max(0, daily_limit - shared_used)
    shared_exhausted = not can_use_shared_budget(db, date_ist=today, daily_limit=daily_limit)

    active_users = max(1, int(db.query(User).filter(User.status == "active").count() or 1))
    byo_row = (
        db.query(UserApiKey)
        .filter(UserApiKey.user_id == user_id, UserApiKey.provider == "groq")
        .first()
    )
    has_byo = byo_row is not None

    if has_byo:
        daily_quota = int(settings.max_daily_ai_reviews_per_user or 20)
    elif shared_exhausted:
        daily_quota = 0
    else:
        daily_quota = compute_dynamic_daily_quota(tokens_left, active_users)

    reviews_used = get_user_reviews_used_today(db, user_id, date_ist=today)
    remaining = max(0, daily_quota - reviews_used)

    return {
        "reviews_used_today": reviews_used,
        "daily_quota": daily_quota,
        "remaining_today": remaining,
        "resets_at_ist": next_ist_midnight_iso(),
        "reset_label": "12:00 AM IST",
        "shared_tokens_used_today": shared_used,
        "shared_token_limit": daily_limit,
        "shared_budget_exhausted": shared_exhausted,
        "has_byo_key": has_byo,
        "byo_key_last4": byo_row.last4 if byo_row else None,
        "byo_key_validated_at": byo_row.validated_at.isoformat() if (byo_row and byo_row.validated_at) else None,
    }
