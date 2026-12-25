"""
pipeline/match.py
-----------------
Stage 3 (`MATCH`): scores enriched jobs against each active user's preferences
and upserts the top N=40 matches above `min_quick_score` into `user_job_matches`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session

from db.models import Job, JobFact, User, UserJobMatch, UserPreference, UserProfile
from pipeline.quick_matcher import compute_quick_score, passes_hard_filters
from pipeline.run_manager import log_event

DEFAULT_TOP_N = 40
FALLBACK_TOP_N = 10


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def run_match(
    db: Session,
    run_id: uuid.UUID,
    top_n: int = DEFAULT_TOP_N,
) -> Dict[str, int]:
    """Run CPU Quick Match for all active users with preferences."""
    active_users = (
        db.query(User, UserPreference, UserProfile)
        .join(UserPreference, UserPreference.user_id == User.id)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .filter(User.status == "active")
        .all()
    )

    job_rows: List[Tuple[Job, Optional[JobFact]]] = (
        db.query(Job, JobFact)
        .outerjoin(JobFact, JobFact.job_id == Job.id)
        .order_by(Job.last_seen_at.desc())
        .all()
    )

    users_matched = 0
    matches_upserted = 0
    fallback_users = 0

    for user, pref, profile in active_users:
        min_score = pref.min_quick_score if pref.min_quick_score is not None else 40.0
        scored: List[Tuple[float, Job]] = []
        hard_filtered_all: List[Tuple[float, Job]] = []

        for job, fact in job_rows:
            if not passes_hard_filters(job, fact, pref, profile):
                continue
            score = compute_quick_score(job, fact, pref, profile)
            hard_filtered_all.append((score, job))
            if score >= min_score:
                scored.append((score, job))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top_candidates = scored[:top_n]

        # Fallback only when strict matching yields 0 results on a non-empty job pool
        if not top_candidates and job_rows:
            fallback_users += 1
            if hard_filtered_all:
                hard_filtered_all.sort(key=lambda pair: pair[0], reverse=True)
                top_candidates = hard_filtered_all[:FALLBACK_TOP_N]
            else:
                muted_ids = {str(x) for x in (pref.muted_company_ids or [])}
                excluded_cos = {str(c).strip().lower() for c in (pref.exclude_companies or []) if str(c).strip()}
                relaxed: List[Tuple[float, Job]] = []
                for job, fact in job_rows:
                    if job.company_id and str(job.company_id) in muted_ids:
                        continue
                    if (job.company or "").strip().lower() in excluded_cos:
                        continue
                    relaxed.append((compute_quick_score(job, fact, pref, profile), job))
                relaxed.sort(key=lambda pair: pair[0], reverse=True)
                top_candidates = relaxed[:FALLBACK_TOP_N]

        if top_candidates:
            users_matched += 1

        for score, job in top_candidates:
            existing = (
                db.query(UserJobMatch)
                .filter(UserJobMatch.user_id == user.id, UserJobMatch.job_id == job.id)
                .first()
            )
            if existing is None:
                db.add(
                    UserJobMatch(
                        id=uuid.uuid4(),
                        user_id=user.id,
                        job_id=job.id,
                        quick_score=score,
                        status="new",
                        created_at=_utcnow(),
                    )
                )
            else:
                existing.quick_score = score
            matches_upserted += 1

        db.commit()

    log_event(
        db,
        run_id,
        "INFO",
        "match",
        f"users_matched={users_matched} matches_upserted={matches_upserted} fallback_users={fallback_users}",
    )
    return {
        "users_matched": users_matched,
        "matches_upserted": matches_upserted,
        "fallback_users": fallback_users,
    }
