"""
pipeline/ingest.py
------------------
Stage 1 (`INGEST`): executes planned SourceAdapter fetches concurrently,
applies §7.3 filter-before-store, trims descriptions to <=6,000 chars, and
atomically upserts into `jobs` (preferring direct ATS `apply_url` as canonical).
"""

from __future__ import annotations

import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from db.models import Company, Job
from pipeline.query_planner import build_ingest_plan
from pipeline.run_manager import log_event
from sources.base import FetchResult, RawJob
from sources.health import record_company_outcome, record_source_outcome
from sources.registry import get_adapter

logger = logging.getLogger(__name__)

MAX_DESCRIPTION_CHARS = 6000

_EARLY_CAREER_RE = re.compile(
    r"\b(intern|internship|co-op|coop|trainee|apprentice|graduate|entry[\s\-]?level|junior|associate|fellow|fresher|campus)\b",
    re.IGNORECASE,
)
_SENIOR_EXCLUDE_RE = re.compile(
    r"\b(director|vice\s+president|vp\b|chief\s+\w+\s+officer|principal\s+engineer|staff\s+engineer|head\s+of)\b",
    re.IGNORECASE,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def passes_filter_before_store(
    job: RawJob,
    active_user_preferences: List[Dict[str, Any]],
) -> bool:
    """§7.3 filter-before-store: drop obviously irrelevant senior roles before DB insert."""
    title = (job.title or "").strip()
    if not title:
        return False

    # Reject executive/senior-only titles unless explicitly tagged intern/graduate
    if _SENIOR_EXCLUDE_RE.search(title) and not _EARLY_CAREER_RE.search(title):
        return False

    if _EARLY_CAREER_RE.search(title):
        return True

    # Otherwise keep if it matches at least one active user's role/field/keyword preferences
    haystack = f"{title} {(job.description or '')[:800]}".lower()
    for pref in active_user_preferences:
        terms = (
            list(pref.get("target_roles") or [])
            + list(pref.get("fields") or [])
            + list(pref.get("include_keywords") or [])
        )
        for term in terms:
            t = str(term).strip().lower()
            if t and t in haystack:
                return True

    # If no active users exist yet (e.g. cold-start), keep non-senior listings
    return len(active_user_preferences) == 0


def upsert_job(db: Session, raw: RawJob) -> Tuple[Job, bool]:
    """Insert or update a job by `dedupe_key`, preferring direct ATS apply URLs."""
    dedupe_key = raw.compute_dedupe_key()
    trimmed_desc = (raw.description or "")[:MAX_DESCRIPTION_CHARS] or None
    now = _utcnow()

    existing = db.query(Job).filter(Job.dedupe_key == dedupe_key).first()
    if existing is None:
        job = Job(
            id=uuid.uuid4(),
            dedupe_key=dedupe_key,
            canonical_url=raw.canonical_url[:1000],
            apply_url=(raw.apply_url or raw.canonical_url)[:1000],
            title=raw.title[:255],
            company=raw.company[:255],
            company_id=raw.company_id,
            location=(raw.location[:255] if raw.location else None),
            remote_flag=raw.remote_flag,
            job_type=(raw.job_type[:40] if raw.job_type else None),
            description=trimmed_desc,
            posted_at=raw.posted_at,
            first_seen_at=now,
            last_seen_at=now,
            source_key=raw.source_key,
            sources=[raw.source_key],
        )
        db.add(job)
        db.flush()
        return job, True

    existing.last_seen_at = now
    srcs = list(existing.sources or [])
    if raw.source_key not in srcs:
        srcs.append(raw.source_key)
        existing.sources = srcs

    # Prefer company's own ATS link over aggregator link
    if raw.is_direct_ats and raw.apply_url:
        existing.apply_url = raw.apply_url[:1000]
        existing.canonical_url = raw.canonical_url[:1000]
        if raw.company_id and not existing.company_id:
            existing.company_id = raw.company_id

    if trimmed_desc and (not existing.description or len(trimmed_desc) > len(existing.description)):
        existing.description = trimmed_desc

    db.flush()
    return existing, False


def run_ingest(
    db: Session,
    run_id: uuid.UUID,
    target_sources: Optional[Sequence[str]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute Stage 1 INGEST across planned healthy sources."""
    plan = build_ingest_plan(db, target_sources=target_sources)
    fetched_total = 0
    kept_total = 0
    dropped_total = 0
    inserted_total = 0
    errors: List[str] = []
    tracked_company_ids = set()

    def _run_source(source_key: str, queries: List[str]) -> Tuple[str, FetchResult]:
        adapter = get_adapter(source_key)
        if adapter is None:
            return source_key, FetchResult(error=f"No adapter registered for '{source_key}'")
        return source_key, adapter.fetch(queries=queries, companies=plan.companies)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_run_source, src_key, queries)
            for src_key, queries in plan.queries_by_source.items()
        ]
        for fut in as_completed(futures):
            src_key, result = fut.result()
            if not dry_run:
                for outcome in result.company_outcomes:
                    tracked_company_ids.add(outcome.company_id)
                    record_company_outcome(
                        db,
                        outcome.company_id,
                        success=outcome.success,
                        job_count=outcome.job_count,
                    )

            if result.error:
                errors.append(f"{src_key}: {result.error}")
                log_event(db, run_id, "ERROR", "ingest", result.error, platform=src_key)
                if not dry_run:
                    record_source_outcome(db, src_key, success=False, error=result.error)
                continue

            src_fetched = len(result.jobs)
            src_kept = 0
            src_dropped = 0
            fetched_total += src_fetched

            for raw_job in result.jobs:
                if not passes_filter_before_store(raw_job, plan.active_user_preferences):
                    src_dropped += 1
                    dropped_total += 1
                    continue
                src_kept += 1
                kept_total += 1
                if not dry_run:
                    _, created = upsert_job(db, raw_job)
                    if created:
                        inserted_total += 1

            if not dry_run:
                record_source_outcome(db, src_key, success=True, fetched_count=src_kept)

            log_event(
                db,
                run_id,
                "INFO",
                "ingest",
                f"fetched={src_fetched} kept={src_kept} dropped={src_dropped}",
                platform=src_key,
            )

    if not dry_run:
        now = _utcnow()
        for comp in plan.companies:
            if comp["id"] in tracked_company_ids:
                continue
            db.query(Company).filter(Company.id == comp["id"]).update(
                {"last_checked_at": now}, synchronize_session=False
            )
        db.commit()

    return {
        "fetched": fetched_total,
        "kept": kept_total,
        "dropped": dropped_total,
        "inserted": inserted_total,
        "skipped_sources": plan.skipped_sources,
        "errors": errors,
    }
