"""
sources/health.py
-----------------
Source and company health tracking + circuit breakers (§7.7).

- Per source: tracks `status` ('healthy' | 'degraded' | 'down'),
  `consecutive_failures`, `last_success_at`, and `avg_yield`. Trips to
  'down' after 3 consecutive failures and recovers via `probe_down_sources()`.
- Per company: tracks `last_checked_at`, `last_job_count`, and
  `consecutive_failures`. Marks 'broken' after 3 consecutive failures.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from db.models import Company, Source
from sources.registry import get_adapter

logger = logging.getLogger(__name__)

SOURCE_FAILURE_THRESHOLD = 3
COMPANY_FAILURE_THRESHOLD = 3


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def record_source_outcome(
    db: Session,
    source_key: str,
    *,
    success: bool,
    fetched_count: int = 0,
    error: Optional[str] = None,
) -> Optional[Source]:
    """Update Source health & trip circuit breaker after 3 consecutive failures."""
    src = db.query(Source).filter(Source.key == source_key).first()
    if src is None:
        return None

    now = _utcnow()
    if success:
        prev_yield = float(src.avg_yield or 0.0)
        src.avg_yield = round(
            float(fetched_count) if prev_yield == 0.0 else (0.7 * prev_yield + 0.3 * float(fetched_count)),
            2,
        )
        src.consecutive_failures = 0
        src.status = "healthy"
        src.last_success_at = now
        if src.notes and src.notes.startswith("last_error:"):
            src.notes = None
    else:
        failures = int(src.consecutive_failures or 0) + 1
        src.consecutive_failures = failures
        src.status = "down" if failures >= SOURCE_FAILURE_THRESHOLD else "degraded"
        if error:
            src.notes = f"last_error: {error[:400]}"

    db.flush()
    return src


def record_company_outcome(
    db: Session,
    company_id: uuid.UUID,
    *,
    success: bool,
    job_count: int = 0,
) -> Optional[Company]:
    """Update Company health & mark 'broken' after 3 consecutive failures."""
    comp = db.query(Company).filter(Company.id == company_id).first()
    if comp is None:
        return None

    comp.last_checked_at = _utcnow()
    if success:
        comp.last_job_count = max(0, int(job_count))
        comp.consecutive_failures = 0
        if comp.status == "broken":
            comp.status = "verified"
    else:
        failures = int(comp.consecutive_failures or 0) + 1
        comp.consecutive_failures = failures
        if failures >= COMPANY_FAILURE_THRESHOLD:
            comp.status = "broken"

    db.flush()
    return comp


def probe_down_sources(db: Session) -> Dict[str, bool]:
    """Probe globally enabled sources currently marked 'down' and recover healthy ones."""
    results: Dict[str, bool] = {}
    down_sources = (
        db.query(Source)
        .filter(Source.globally_enabled.is_(True), Source.status == "down")
        .all()
    )
    now = _utcnow()
    for src in down_sources:
        adapter = get_adapter(src.key)
        if adapter is None:
            results[src.key] = False
            continue
        try:
            ok = bool(adapter.health_probe())
        except Exception as exc:
            logger.warning("Health probe failed for %s: %s", src.key, exc)
            ok = False

        results[src.key] = ok
        if ok:
            src.status = "healthy"
            src.consecutive_failures = 0
            src.last_success_at = now
            if src.notes and src.notes.startswith("last_error:"):
                src.notes = None

    db.commit()
    return results
