"""
pipeline/retention.py
---------------------
Scheduled data-retention cleanup keeping Supabase DB well under the 500 MB cap:
  - 30-day `jobs` cleanup (preserving jobs saved/applied/interviewing/offer by any user)
  - 14-day `pipeline_events` cleanup
  - 7-day unredeemed `pending` user cleanup
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict

from sqlalchemy.orm import Session

from db.models import Job, PipelineEvent, User, UserJobMatch

PRESERVED_MATCH_STATUSES = ("saved", "applied", "interviewing", "offer")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def run_retention(
    db: Session,
    job_days: int = 30,
    event_days: int = 14,
    pending_user_days: int = 7,
) -> Dict[str, int]:
    """Prune expired jobs, pipeline events, and stale unredeemed pending users."""
    now = _utcnow()
    job_cutoff = now - timedelta(days=job_days)
    event_cutoff = now - timedelta(days=event_days)
    pending_cutoff = now - timedelta(days=pending_user_days)

    preserved_job_ids = (
        db.query(UserJobMatch.job_id)
        .filter(UserJobMatch.status.in_(PRESERVED_MATCH_STATUSES))
        .distinct()
    )

    jobs_deleted = (
        db.query(Job)
        .filter(Job.last_seen_at < job_cutoff, ~Job.id.in_(preserved_job_ids))
        .delete(synchronize_session=False)
    )

    events_deleted = (
        db.query(PipelineEvent)
        .filter(PipelineEvent.ts < event_cutoff)
        .delete(synchronize_session=False)
    )

    pending_users_deleted = (
        db.query(User)
        .filter(User.status == "pending", User.created_at < pending_cutoff)
        .delete(synchronize_session=False)
    )

    db.commit()
    return {
        "jobs_deleted": jobs_deleted,
        "events_deleted": events_deleted,
        "pending_users_deleted": pending_users_deleted,
    }
