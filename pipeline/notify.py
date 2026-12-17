"""
pipeline/notify.py
------------------
Stage 5 (`NOTIFY`): creates idempotent in-app and digest notifications for
un-notified matches respecting each user's `digest_mode` and wall-clock budget.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from db.models import Notification, User, UserJobMatch, UserPreference
from pipeline.run_manager import WallClockBudget, log_event

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _matches_digest_window(digest_mode: str, current_utc_hour: int) -> bool:
    mode = (digest_mode or "both").strip().lower()
    if mode == "off":
        return False
    if mode == "both":
        return True
    if mode == "morning":
        return current_utc_hour < 10  # 03:30 UTC (09:00 IST)
    if mode == "evening":
        return current_utc_hour >= 10  # 15:30 UTC (21:00 IST)
    return True


def run_notify(
    db: Session,
    run_id: uuid.UUID,
    budget: Optional[WallClockBudget] = None,
    dry_run: bool = False,
    utc_hour_override: Optional[int] = None,
) -> Dict[str, int]:
    """Create idempotent digest notifications for active users with un-notified matches."""
    now = _utcnow()
    utc_hour = now.hour if utc_hour_override is None else utc_hour_override

    active_users = (
        db.query(User, UserPreference)
        .join(UserPreference, UserPreference.user_id == User.id)
        .filter(User.status == "active")
        .all()
    )

    notified_users = 0
    notifications_created = 0

    for user, pref in active_users:
        if budget and budget.should_stop_hard():
            log_event(db, run_id, "WARNING", "notify", "Hard wall-clock budget reached; stopping notify.")
            break

        if not _matches_digest_window(pref.digest_mode, utc_hour):
            continue

        unnotified = (
            db.query(UserJobMatch)
            .filter(UserJobMatch.user_id == user.id, UserJobMatch.notified_at.is_(None))
            .order_by(UserJobMatch.quick_score.desc())
            .all()
        )
        if not unnotified:
            continue

        idem_key = f"{user.id}:{run_id}:email_digest"
        existing_notif = (
            db.query(Notification)
            .filter(Notification.idempotency_key == idem_key)
            .first()
        )
        if existing_notif is not None:
            continue

        if not dry_run:
            db.add(
                Notification(
                    id=uuid.uuid4(),
                    user_id=user.id,
                    run_id=run_id,
                    type="digest",
                    channel="email",
                    payload={"match_count": len(unnotified), "match_ids": [str(m.id) for m in unnotified[:20]]},
                    idempotency_key=idem_key,
                    sent_at=now,
                    status="pending_provider" if not dry_run else "dry_run",
                )
            )
            for m in unnotified:
                m.notified_at = now
            db.commit()

        notified_users += 1
        notifications_created += 1

    log_event(
        db,
        run_id,
        "INFO",
        "notify",
        f"notified_users={notified_users} notifications_created={notifications_created}",
    )
    return {
        "notified_users": notified_users,
        "notifications_created": notifications_created,
    }
