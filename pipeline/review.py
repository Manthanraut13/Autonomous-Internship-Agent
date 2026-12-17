"""
pipeline/review.py
------------------
Stage 4 (`REVIEW`): runs Groq LLM evaluation on top Quick-Matched candidates
per active user, logging `llm_usage` and respecting per-user daily caps and
wall-clock budgets.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from config.settings import settings
from db.models import Job, JobFact, LlmUsage, User, UserApiKey, UserJobMatch, UserProfile
from pipeline.run_manager import WallClockBudget, log_event
from tools.crypto import decrypt_secret
from tools.jd_matcher import match_resume_to_job


def _ist_today():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).date()


def run_review(
    db: Session,
    run_id: uuid.UUID,
    budget: Optional[WallClockBudget] = None,
    per_user_limit: Optional[int] = None,
) -> Dict[str, int]:
    """Evaluate top un-reviewed matches per active user using Groq LLM."""
    cap = per_user_limit if per_user_limit is not None else settings.max_daily_ai_reviews_per_user
    today_ist = _ist_today()

    active_users = (
        db.query(User, UserProfile)
        .join(UserProfile, UserProfile.user_id == User.id)
        .filter(User.status == "active")
        .all()
    )

    reviewed_count = 0
    tokens_total = 0

    for user, profile in active_users:
        if budget and budget.should_stop_hard():
            log_event(db, run_id, "WARNING", "review", "Hard wall-clock budget reached; stopping review.")
            break

        digest = profile.profile_digest or profile.headline or ""
        if not digest.strip():
            continue

        byo_row = (
            db.query(UserApiKey)
            .filter(UserApiKey.user_id == user.id, UserApiKey.provider == "groq")
            .first()
        )
        api_key: Optional[str] = None
        key_source = "shared"
        if byo_row is not None:
            try:
                api_key = decrypt_secret(byo_row.encrypted_key)
                key_source = "user"
            except Exception:
                api_key = None

        candidates = (
            db.query(UserJobMatch, Job, JobFact)
            .join(Job, Job.id == UserJobMatch.job_id)
            .outerjoin(JobFact, JobFact.job_id == Job.id)
            .filter(UserJobMatch.user_id == user.id, UserJobMatch.ai_score.is_(None))
            .order_by(UserJobMatch.quick_score.desc())
            .limit(cap)
            .all()
        )

        for match, job, fact in candidates:
            if budget and budget.should_stop_hard():
                break

            facts_text = ""
            if fact is not None:
                facts_text = f"Skills: {', '.join(fact.required_skills or [])}; Seniority: {fact.seniority}; Domain: {fact.domain}"

            res = match_resume_to_job(
                resume_text=digest,
                job_description=job.description or "",
                api_key=api_key,
                job_facts_text=facts_text,
            )

            if res.get("score") is not None:
                match.ai_score = float(res["score"])
                match.ai_reasoning = res.get("reasoning")
                match.key_matches = list(res.get("key_matches") or [])
                reviewed_count += 1

                t_in = int(res.get("tokens_in") or 0)
                t_out = int(res.get("tokens_out") or 0)
                tokens_total += t_in + t_out
                db.add(
                    LlmUsage(
                        id=uuid.uuid4(),
                        user_id=user.id,
                        date=today_ist,
                        model=res.get("model") or settings.groq_model,
                        key_source=key_source,
                        calls=1,
                        tokens_in=t_in,
                        tokens_out=t_out,
                    )
                )
        db.commit()

    log_event(
        db,
        run_id,
        "INFO",
        "review",
        f"reviewed={reviewed_count} tokens_total={tokens_total}",
    )
    return {"reviewed": reviewed_count, "tokens_total": tokens_total}
