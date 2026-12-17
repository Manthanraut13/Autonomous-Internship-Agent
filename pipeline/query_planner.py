"""
pipeline/query_planner.py
-------------------------
Stage 1 planner: aggregates active users' preferences with round-robin fairness,
filters to globally enabled & healthy sources, and prioritizes watchlisted
verified companies ordered by `last_checked_at ASC NULLS FIRST` (capped at 600).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set

from sqlalchemy.orm import Session

from db.models import Company, Source, User, UserPreference

MAX_COMPANIES_PER_RUN = 600
MAX_QUERIES_PER_RUN = 40


@dataclass
class IngestPlan:
    """Planned queries, companies, and active-user filter context for Stage 1."""

    queries_by_source: Dict[str, List[str]] = field(default_factory=dict)
    companies: List[Dict[str, Any]] = field(default_factory=list)
    active_user_preferences: List[Dict[str, Any]] = field(default_factory=list)
    skipped_sources: List[str] = field(default_factory=list)


def _round_robin_merge(per_user_lists: List[List[str]], max_items: int) -> List[str]:
    """Merge per-user query lists in round-robin order, deduplicating case-insensitively."""
    merged: List[str] = []
    seen: Set[str] = set()
    if not per_user_lists:
        return merged

    max_len = max((len(lst) for lst in per_user_lists), default=0)
    for idx in range(max_len):
        for lst in per_user_lists:
            if idx >= len(lst):
                continue
            q = str(lst[idx]).strip()
            if not q:
                continue
            key = q.lower()
            if key not in seen:
                seen.add(key)
                merged.append(q)
                if len(merged) >= max_items:
                    return merged
    return merged


def build_ingest_plan(
    db: Session,
    max_companies: int = MAX_COMPANIES_PER_RUN,
    target_sources: Optional[Sequence[str]] = None,
) -> IngestPlan:
    """Build a fair, health-aware Stage 1 ingestion plan from active users & sources."""
    target_set = {s.strip() for s in target_sources} if target_sources else None

    all_sources = db.query(Source).all()
    healthy_sources: List[Source] = []
    skipped_sources: List[str] = []
    for src in all_sources:
        if target_set is not None and src.key not in target_set:
            continue
        if not src.globally_enabled or src.status == "down":
            skipped_sources.append(src.key)
            continue
        healthy_sources.append(src)

    # Fetch active users' preferences
    rows = (
        db.query(UserPreference)
        .join(User, User.id == UserPreference.user_id)
        .filter(User.status == "active")
        .all()
    )

    active_prefs: List[Dict[str, Any]] = []
    per_user_queries: List[List[str]] = []
    watchlisted_ids: Set[str] = set()

    for pref in rows:
        user_q: List[str] = []
        for field_list in (pref.target_roles or [], pref.fields or [], pref.include_keywords or []):
            for item in field_list:
                val = str(item).strip()
                if val and val not in user_q:
                    user_q.append(val)
        per_user_queries.append(user_q)

        for cid in (pref.watchlist_company_ids or []):
            watchlisted_ids.add(str(cid))

        active_prefs.append(
            {
                "user_id": str(pref.user_id),
                "job_types": list(pref.job_types or []),
                "target_roles": list(pref.target_roles or []),
                "fields": list(pref.fields or []),
                "include_keywords": list(pref.include_keywords or []),
                "enabled_sources": list(pref.enabled_sources or []),
            }
        )

    merged_queries = _round_robin_merge(per_user_queries, MAX_QUERIES_PER_RUN)
    if not merged_queries:
        merged_queries = ["intern", "internship", "entry level"]

    queries_by_source: Dict[str, List[str]] = {
        src.key: list(merged_queries) for src in healthy_sources
    }

    # Select verified companies: watchlisted first, then least-recently-checked
    verified_companies = (
        db.query(Company)
        .filter(Company.status == "verified")
        .order_by(Company.last_checked_at.asc().nulls_first(), Company.created_at.asc())
        .all()
    )

    watchlisted_comps: List[Company] = []
    other_comps: List[Company] = []
    for comp in verified_companies:
        if str(comp.id) in watchlisted_ids:
            watchlisted_comps.append(comp)
        else:
            other_comps.append(comp)

    selected_companies = (watchlisted_comps + other_comps)[:max_companies]
    company_dicts = [
        {
            "id": comp.id,
            "name": comp.name,
            "domain": comp.domain,
            "careers_url": comp.careers_url,
            "ats_type": comp.ats_type,
            "ats_slug": comp.ats_slug,
            "tags": list(comp.tags or []),
        }
        for comp in selected_companies
    ]

    return IngestPlan(
        queries_by_source=queries_by_source,
        companies=company_dicts,
        active_user_preferences=active_prefs,
        skipped_sources=skipped_sources,
    )
