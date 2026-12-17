"""
pipeline/quick_matcher.py
-------------------------
Stage 3 deterministic hard-filtering and domain-agnostic `quick_score` (0-100)
using 0 LLM tokens.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from db.models import Job, JobFact, UserPreference, UserProfile
from tools.semantic_matcher import cosine_similarity


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def passes_hard_filters(
    job: Job,
    fact: Optional[JobFact],
    pref: UserPreference,
    profile: Optional[UserProfile],
) -> bool:
    """Apply per-user hard filters before scoring."""
    # Enabled sources
    enabled_sources = list(pref.enabled_sources or [])
    if enabled_sources and job.source_key not in enabled_sources:
        return False

    # Muted company IDs
    muted_ids = {str(cid) for cid in (pref.muted_company_ids or [])}
    if job.company_id and str(job.company_id) in muted_ids:
        return False

    # Excluded company names
    comp_lower = (job.company or "").strip().lower()
    for exc_comp in (pref.exclude_companies or []):
        if str(exc_comp).strip().lower() and str(exc_comp).strip().lower() in comp_lower:
            return False

    # Job type filter
    allowed_types = {str(t).strip().lower() for t in (pref.job_types or []) if str(t).strip()}
    if allowed_types and job.job_type and job.job_type.strip().lower() not in allowed_types:
        return False

    # Seniority compatibility
    user_level = (profile.experience_level if profile else "intern") or "intern"
    job_seniority = (fact.seniority if fact else None) or "entry"
    if user_level in ("intern", "entry") and job_seniority == "senior":
        return False

    # Max age days
    max_age = pref.max_age_days if pref.max_age_days is not None else 7
    ref_dt = job.posted_at or job.first_seen_at
    if ref_dt and ref_dt < _utcnow() - timedelta(days=max_age):
        return False

    # Remote / location filter
    remote_mode = (pref.remote_mode or "any").strip().lower()
    if remote_mode == "remote" and not job.remote_flag and "remote" not in (job.location or "").lower():
        return False

    locations = [str(loc).strip().lower() for loc in (pref.locations or []) if str(loc).strip()]
    if locations:
        job_loc = (job.location or "").lower()
        is_remote = bool(job.remote_flag) or "remote" in job_loc
        if not (any(loc in job_loc for loc in locations) or (remote_mode != "onsite" and is_remote)):
            return False

    haystack = f"{job.title or ''} {job.description or ''}".lower()

    # Exclude keywords
    for kw in (pref.exclude_keywords or []):
        k = str(kw).strip().lower()
        if k and k in haystack:
            return False

    # Include keywords (if specified, at least one must match)
    include_kws = [str(kw).strip().lower() for kw in (pref.include_keywords or []) if str(kw).strip()]
    if include_kws and not any(k in haystack for k in include_kws):
        return False

    return True


def compute_quick_score(
    job: Job,
    fact: Optional[JobFact],
    pref: UserPreference,
    profile: Optional[UserProfile],
) -> float:
    """Compute a deterministic 0-100 score from embeddings, skill overlap, and preference fit."""
    # 1. Semantic embedding similarity (0 - 50 pts)
    sim = cosine_similarity(
        profile.profile_embedding if profile else None,
        fact.embedding if fact else None,
    )
    emb_pts = sim * 50.0

    # 2. Skill overlap (0 - 30 pts)
    user_skills = {str(s).strip().lower() for s in ((profile.skills if profile else None) or []) if str(s).strip()}
    job_skills = {str(s).strip().lower() for s in ((fact.required_skills if fact else None) or []) if str(s).strip()}
    if user_skills and job_skills:
        overlap = len(user_skills & job_skills) / max(1, min(len(job_skills), 8))
        skill_pts = min(30.0, overlap * 30.0)
    elif user_skills:
        title_desc = f"{job.title or ''} {(job.description or '')[:600]}".lower()
        hits = sum(1 for s in user_skills if s in title_desc)
        skill_pts = min(30.0, (hits / max(1, min(len(user_skills), 6))) * 30.0)
    else:
        skill_pts = 10.0

    # 3. Role / field / watchlist fit (0 - 20 pts + 10 watchlist bonus)
    fit_pts = 0.0
    title_lower = (job.title or "").lower()
    role_terms = [str(r).strip().lower() for r in (pref.target_roles or []) + (pref.fields or []) if str(r).strip()]
    if role_terms:
        if any(term in title_lower for term in role_terms):
            fit_pts += 15.0
        elif fact and fact.domain and any(fact.domain in term or term in fact.domain for term in role_terms):
            fit_pts += 10.0
    else:
        fit_pts += 10.0

    watchlist_ids = {str(cid) for cid in (pref.watchlist_company_ids or [])}
    if job.company_id and str(job.company_id) in watchlist_ids:
        fit_pts += 10.0

    return round(min(100.0, emb_pts + skill_pts + fit_pts), 2)
