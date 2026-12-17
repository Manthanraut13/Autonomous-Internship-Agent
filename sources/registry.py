"""
sources/registry.py
-------------------
Adapter registry mapping `sources.key` to `SourceAdapter` implementations.
Includes interim Phase 2 wrappers delegating to existing Greenhouse, Lever,
Ashby, Remotive, and Himalayas helpers in `tools/job_api.py` until Phase 4
replaces them with dedicated polite HTTP adapters.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from sources.base import FetchResult, RawJob, SourceAdapter

logger = logging.getLogger(__name__)

_ADAPTERS: Dict[str, SourceAdapter] = {}


def register_adapter(adapter: SourceAdapter) -> None:
    if not adapter.key:
        raise ValueError("SourceAdapter must define a non-empty key")
    _ADAPTERS[adapter.key] = adapter


def get_adapter(key: str) -> Optional[SourceAdapter]:
    return _ADAPTERS.get(key)


def list_adapters() -> List[SourceAdapter]:
    return list(_ADAPTERS.values())


def _dict_to_raw_job(item: Dict[str, Any], source_key: str, is_direct_ats: bool = False, company_id=None) -> Optional[RawJob]:
    link = (item.get("link") or item.get("apply_url") or "").strip()
    title = (item.get("title") or "").strip()
    company = (item.get("company") or "").strip()
    if not link or not title or not company:
        return None
    return RawJob(
        title=title[:255],
        company=company[:255],
        canonical_url=link[:1000],
        apply_url=(item.get("apply_url") or link)[:1000],
        location=(item.get("location") or None),
        remote_flag=(item.get("remote_flag") if "remote_flag" in item else ("remote" in str(item.get("location") or "").lower())),
        job_type=item.get("role_type") or item.get("job_type"),
        description=item.get("description"),
        posted_at=item.get("posted_at") if not isinstance(item.get("posted_at"), str) else None,
        source_key=source_key,
        company_id=company_id,
        is_direct_ats=is_direct_ats,
    )


class _InterimAtsBoardAdapter(SourceAdapter):
    """Interim Phase 2 adapter for Greenhouse/Lever/Ashby company boards."""

    def __init__(self, key: str, ats_type: str, fn_name: str) -> None:
        self.key = key
        self.kind = "ats_api"
        self._ats_type = ats_type
        self._fn_name = fn_name

    def fetch(self, queries: List[str], companies: List[Dict[str, Any]], **kwargs: Any) -> FetchResult:
        try:
            import tools.job_api as job_api
            fetcher = getattr(job_api, self._fn_name, None)
            if fetcher is None:
                return FetchResult(error=f"Missing {self._fn_name} in tools.job_api")
        except Exception as exc:
            return FetchResult(error=str(exc))

        raw_jobs: List[RawJob] = []
        matching_companies = [c for c in companies if c.get("ats_type") == self._ats_type and c.get("ats_slug")]
        for comp in matching_companies:
            try:
                items = fetcher(comp["ats_slug"])
                for item in items or []:
                    rj = _dict_to_raw_job(item, self.key, is_direct_ats=True, company_id=comp.get("id"))
                    if rj is not None:
                        raw_jobs.append(rj)
            except Exception as exc:
                logger.warning("Interim %s fetch failed for %s: %s", self.key, comp.get("ats_slug"), exc)
        return FetchResult(jobs=raw_jobs, fetched_count=len(raw_jobs))


class _InterimAggregatorAdapter(SourceAdapter):
    """Interim Phase 2 adapter for Remotive and Himalayas public APIs."""

    def __init__(self, key: str, fn_name: str) -> None:
        self.key = key
        self.kind = "aggregator_api"
        self._fn_name = fn_name

    def fetch(self, queries: List[str], companies: List[Dict[str, Any]], **kwargs: Any) -> FetchResult:
        try:
            import tools.job_api as job_api
            fetcher = getattr(job_api, self._fn_name, None)
            if fetcher is None:
                return FetchResult(error=f"Missing {self._fn_name} in tools.job_api")
            items = fetcher(queries=queries) if queries else fetcher()
        except Exception as exc:
            return FetchResult(jobs=[], fetched_count=0, error=str(exc))

        raw_jobs: List[RawJob] = []
        for item in items or []:
            rj = _dict_to_raw_job(item, self.key, is_direct_ats=False)
            if rj is not None:
                raw_jobs.append(rj)
        return FetchResult(jobs=raw_jobs, fetched_count=len(raw_jobs))


class _PlaceholderPhase4Adapter(SourceAdapter):
    """Placeholder adapter for sources implemented in Phase 4."""

    def __init__(self, key: str, kind: str) -> None:
        self.key = key
        self.kind = kind

    def fetch(self, queries: List[str], companies: List[Dict[str, Any]], **kwargs: Any) -> FetchResult:
        return FetchResult(jobs=[], fetched_count=0)


def _register_defaults() -> None:
    register_adapter(_InterimAtsBoardAdapter("ats_greenhouse", "greenhouse", "_fetch_greenhouse_board"))
    register_adapter(_InterimAtsBoardAdapter("ats_lever", "lever", "_fetch_lever_board"))
    register_adapter(_InterimAtsBoardAdapter("ats_ashby", "ashby", "_fetch_ashby_board"))
    register_adapter(_PlaceholderPhase4Adapter("ats_smartrecruiters", "ats_api"))
    register_adapter(_PlaceholderPhase4Adapter("ats_recruitee", "ats_api"))
    register_adapter(_PlaceholderPhase4Adapter("jsonld_careers", "jsonld"))
    register_adapter(_PlaceholderPhase4Adapter("adzuna", "aggregator_api"))
    register_adapter(_InterimAggregatorAdapter("remotive", "fetch_remotive_jobs"))
    register_adapter(_InterimAggregatorAdapter("himalayas", "fetch_himalayas_jobs"))
    register_adapter(_PlaceholderPhase4Adapter("curated_feeds", "feed"))


_register_defaults()
