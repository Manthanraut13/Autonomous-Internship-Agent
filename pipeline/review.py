"""
pipeline/review.py
------------------
Stage 4 (`REVIEW`): runs Groq LLM evaluation on top Quick-Matched candidates
per active user, enforcing:
- Dynamic per-user daily AI quota (§2.2)
- Global 80% shared daily token budget cutoff (§6)
- Per-model rotation across Groq models with remaining budget
- Full BYO-key bypass (encrypted at rest via `tools.crypto`)
- Wall-clock budget guard
"""

from __future__ import annotations

import logging
import uuid
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import settings
from db.models import Job, JobFact, LlmUsage, User, UserApiKey, UserJobMatch, UserProfile
from pipeline.quota import (
    can_use_shared_budget,
    compute_dynamic_daily_quota,
    get_shared_tokens_used_today,
    get_user_reviews_used_today,
    ist_today,
)
from pipeline.run_manager import WallClockBudget, log_event
from tools.crypto import decrypt_secret
from tools.jd_matcher import match_resume_to_job

logger = logging.getLogger(__name__)

ROTATION_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.6-27b",
]


def _available_shared_models(db: Session, today_ist, daily_limit: int) -> List[str]:
    """Return configured models whose per-model shared budget is below 80%."""
    ordered: List[str] = []
    for m in [settings.groq_model] + ROTATION_MODELS:
        if m and m not in ordered:
            ordered.append(m)
    return [
        m
        for m in ordered
        if can_use_shared_budget(db, date_ist=today_ist, daily_limit=daily_limit, model=m)
    ]


def run_review(
    db: Session,
    run_id: uuid.UUID,
    budget: Optional[WallClockBudget] = None,
    per_user_limit: Optional[int] = None,
) -> Dict[str, int]:
    """Evaluate top un-reviewed matches per active user using Groq LLM."""
    today_ist = ist_today()
    daily_limit = int(settings.groq_daily_token_limit or 200_000)
    max_cap = int(per_user_limit if per_user_limit is not None else settings.max_daily_ai_reviews_per_user)

    active_users = (
        db.query(User, UserProfile)
        .join(UserProfile, UserProfile.user_id == User.id)
        .filter(User.status == "active")
        .all()
    )
    active_user_count = max(1, len(active_users))

    reviewed_count = 0
    tokens_total = 0
    skipped_shared_budget = 0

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
            except Exception as exc:
                logger.warning("Failed to decrypt BYO key for user %s: %s", user.id, exc)
                api_key = None

        used_today = get_user_reviews_used_today(db, user.id, date_ist=today_ist)

        if key_source == "user":
            user_quota = max_cap
        else:
            if not can_use_shared_budget(db, date_ist=today_ist, daily_limit=daily_limit):
                skipped_shared_budget += 1
                continue
            shared_used = get_shared_tokens_used_today(db, date_ist=today_ist)
            tokens_left = max(0, daily_limit - shared_used)
            dynamic_q = compute_dynamic_daily_quota(tokens_left, active_user_count, max_cap=max_cap)
            user_quota = min(max_cap, dynamic_q) if per_user_limit is None else min(per_user_limit, dynamic_q)

        remaining_for_user = max(0, user_quota - used_today)
        if remaining_for_user <= 0:
            continue

        candidates = (
            db.query(UserJobMatch, Job, JobFact)
            .join(Job, Job.id == UserJobMatch.job_id)
            .outerjoin(JobFact, JobFact.job_id == Job.id)
            .filter(UserJobMatch.user_id == user.id, UserJobMatch.ai_score.is_(None))
            .order_by(UserJobMatch.quick_score.desc())
            .limit(remaining_for_user)
            .all()
        )

        for match, job, fact in candidates:
            if budget and budget.should_stop_hard():
                break

            models_for_call: Optional[List[str]] = None
            if key_source == "shared":
                if not can_use_shared_budget(db, date_ist=today_ist, daily_limit=daily_limit):
                    skipped_shared_budget += 1
                    break
                models_for_call = _available_shared_models(db, today_ist, daily_limit)
                if not models_for_call:
                    skipped_shared_budget += 1
                    break

            facts_text = ""
            if fact is not None:
                facts_text = (
                    f"Skills: {', '.join(fact.required_skills or [])}; "
                    f"Seniority: {fact.seniority}; Domain: {fact.domain}"
                )

            try:
                res = match_resume_to_job(
                    resume_text=digest,
                    job_description=job.description or "",
                    api_key=api_key,
                    job_facts_text=facts_text,
                    models=models_for_call,
                )
            except Exception as exc:
                logger.warning("Review failed for user %s job %s: %s", user.id, job.id, exc)
                continue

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
                db.flush()
        db.commit()

    log_event(
        db,
        run_id,
        "INFO",
        "review",
        f"reviewed={reviewed_count} tokens_total={tokens_total} skipped_shared_budget={skipped_shared_budget}",
    )
    return {
        "reviewed": reviewed_count,
        "tokens_total": tokens_total,
        "skipped_shared_budget": skipped_shared_budget,
    }
