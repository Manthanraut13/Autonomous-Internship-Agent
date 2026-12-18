"""
pipeline/notify.py
------------------
Stage 5 (`NOTIFY`): creates idempotent in-app and email digest notifications
for un-notified matches respecting each user's `digest_mode`, dispatches via
`tools.digest_mailer`, and marks `notified_at`.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from db.models import Job, Notification, User, UserJobMatch, UserPreference
from pipeline.run_manager import WallClockBudget, log_event
from tools.digest_mailer import build_digest_content, send_digest_email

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
    """Create idempotent in-app + email digest notifications for active users."""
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
    emails_sent = 0
    emails_failed = 0

    for user, pref in active_users:
        if budget and budget.should_stop_hard():
            log_event(db, run_id, "WARNING", "notify", "Hard wall-clock budget reached; stopping notify.")
            break

        if not _matches_digest_window(pref.digest_mode, utc_hour):
            continue

        rows = (
            db.query(UserJobMatch, Job)
            .join(Job, Job.id == UserJobMatch.job_id)
            .filter(UserJobMatch.user_id == user.id, UserJobMatch.notified_at.is_(None))
            .order_by(UserJobMatch.ai_score.desc().nullslast(), UserJobMatch.quick_score.desc())
            .all()
        )
        if not rows:
            continue

        email_idem_key = f"{user.id}:{run_id}:email_digest"
        in_app_idem_key = f"{user.id}:{run_id}:in_app_digest"

        existing_email = (
            db.query(Notification).filter(Notification.idempotency_key == email_idem_key).first()
        )
        existing_in_app = (
            db.query(Notification).filter(Notification.idempotency_key == in_app_idem_key).first()
        )
        if existing_email is not None and existing_in_app is not None:
            continue

        digest_items: List[Dict[str, Any]] = [
            {
                "match_id": str(match.id),
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "quick_score": match.quick_score,
                "ai_score": match.ai_score,
            }
            for match, job in rows[:20]
        ]
        payload = {
            "match_count": len(rows),
            "match_ids": [str(m.id) for m, _ in rows[:20]],
            "top_matches": digest_items[:5],
        }

        if not dry_run:
            if existing_in_app is None:
                db.add(
                    Notification(
                        id=uuid.uuid4(),
                        user_id=user.id,
                        run_id=run_id,
                        type="digest",
                        channel="in_app",
                        payload=payload,
                        idempotency_key=in_app_idem_key,
                        sent_at=now,
                        status="sent",
                    )
                )
                notifications_created += 1

            if existing_email is None:
                email_notif_id = uuid.uuid4()
                subject, html_body, text_body = build_digest_content(
                    user_name=user.name,
                    matches=digest_items,
                    notification_id=str(email_notif_id),
                )
                delivery_status, delivery_err = send_digest_email(
                    to_email=user.email,
                    subject=subject,
                    html_body=html_body,
                    text_body=text_body,
                )
                if delivery_status == "sent":
                    emails_sent += 1
                elif delivery_status == "failed":
                    emails_failed += 1

                db.add(
                    Notification(
                        id=email_notif_id,
                        user_id=user.id,
                        run_id=run_id,
                        type="digest",
                        channel="email",
                        payload=payload,
                        idempotency_key=email_idem_key,
                        sent_at=now,
                        status=delivery_status,
                        error=delivery_err,
                    )
                )
                notifications_created += 1

            for match, _ in rows:
                match.notified_at = now
            db.commit()
        else:
            notifications_created += 2

        notified_users += 1

    log_event(
        db,
        run_id,
        "INFO",
        "notify",
        f"notified_users={notified_users} notifications_created={notifications_created} emails_sent={emails_sent} emails_failed={emails_failed}",
    )
    return {
        "notified_users": notified_users,
        "notifications_created": notifications_created,
        "emails_sent": emails_sent,
        "emails_failed": emails_failed,
    }
