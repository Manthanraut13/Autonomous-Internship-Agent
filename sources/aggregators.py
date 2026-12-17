"""
sources/aggregators.py
----------------------
Phase 4 official aggregator API adapters (§7.1):
- Adzuna (`adzuna`): official REST API (requires ADZUNA_APP_ID & ADZUNA_API_KEY).
- Remotive (`remotive`): public remote jobs API.
- Himalayas (`himalayas`): public remote jobs API.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from sources.ats_adapters import _clean_html_text, _parse_iso_datetime
from sources.base import FetchResult, RawJob, SourceAdapter
from sources.http_client import PoliteHttpClient, polite_client

logger = logging.getLogger(__name__)


class AdzunaAdapter(SourceAdapter):
    """Official Adzuna Jobs API adapter."""

    key = "adzuna"
    kind = "aggregator_api"

    def __init__(
        self,
        *,
        app_id: Optional[str] = None,
        api_key: Optional[str] = None,
        country: str = "in",
        http_client: Optional[PoliteHttpClient] = None,
    ) -> None:
        self._app_id = app_id
        self._api_key = api_key
        self._country = country
        self._http = http_client or polite_client

    def _resolve_credentials(self) -> tuple[str, str]:
        if self._app_id and self._api_key:
            return self._app_id, self._api_key
        try:
            from config.settings import settings

            return (settings.adzuna_app_id or "").strip(), (settings.adzuna_api_key or "").strip()
        except Exception:
            return "", ""

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        app_id, api_key = self._resolve_credentials()
        if not app_id or not api_key:
            logger.info("Adzuna credentials not configured; skipping adzuna fetch")
            return FetchResult(jobs=[], fetched_count=0)

        search_queries = [q.strip() for q in (queries or ["intern"]) if q.strip()][:3]
        if not search_queries:
            search_queries = ["intern"]

        all_jobs: List[RawJob] = []
        seen_urls = set()
        errors = 0

        for q in search_queries:
            params = urlencode(
                {
                    "app_id": app_id,
                    "app_key": api_key,
                    "what": q,
                    "results_per_page": 25,
                }
            )
            url = f"https://api.adzuna.com/v1/api/jobs/{self._country}/search/1?{params}"
            try:
                resp = self._http.get(url)
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code} from Adzuna")
                payload = resp.json()
                for item in payload.get("results") or []:
                    title = str(item.get("title") or "").strip()
                    link = str(item.get("redirect_url") or "").strip()
                    comp_obj = item.get("company") or {}
                    company = str(
                        comp_obj.get("display_name") if isinstance(comp_obj, dict) else comp_obj or ""
                    ).strip()
                    if not title or not link or not company or link in seen_urls:
                        continue
                    seen_urls.add(link)
                    loc_obj = item.get("location") or {}
                    location = (
                        loc_obj.get("display_name") if isinstance(loc_obj, dict) else str(loc_obj or "")
                    )
                    all_jobs.append(
                        RawJob(
                            title=title[:255],
                            company=company[:255],
                            canonical_url=link[:1000],
                            apply_url=link[:1000],
                            location=(str(location)[:255] if location else None),
                            remote_flag="remote" in str(location or "").lower(),
                            job_type=(str(item.get("contract_type"))[:40] if item.get("contract_type") else None),
                            description=_clean_html_text(item.get("description")),
                            posted_at=_parse_iso_datetime(item.get("created")),
                            source_key=self.key,
                            is_direct_ats=False,
                        )
                    )
            except Exception as exc:
                errors += 1
                logger.warning("Adzuna query '%s' failed: %s", q, exc)

        if errors == len(search_queries) and not all_jobs:
            return FetchResult(error="All Adzuna queries failed")
        return FetchResult(jobs=all_jobs, fetched_count=len(all_jobs))


class RemotiveAdapter(SourceAdapter):
    """Official Remotive public API adapter."""

    key = "remotive"
    kind = "aggregator_api"

    def __init__(self, http_client: Optional[PoliteHttpClient] = None) -> None:
        self._http = http_client or polite_client

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        search = (queries[0].strip() if queries else "")
        url = "https://remotive.com/api/remote-jobs"
        if search:
            url = f"{url}?{urlencode({'search': search, 'limit': 50})}"
        try:
            resp = self._http.get(url)
            if resp.status_code != 200:
                return FetchResult(error=f"HTTP {resp.status_code} from Remotive")
            payload = resp.json()
        except Exception as exc:
            return FetchResult(error=str(exc))

        out: List[RawJob] = []
        for item in payload.get("jobs") or []:
            title = str(item.get("title") or "").strip()
            company = str(item.get("company_name") or "").strip()
            link = str(item.get("url") or "").strip()
            if not title or not company or not link:
                continue
            location = str(item.get("candidate_required_location") or "Remote").strip()
            out.append(
                RawJob(
                    title=title[:255],
                    company=company[:255],
                    canonical_url=link[:1000],
                    apply_url=link[:1000],
                    location=location[:255],
                    remote_flag=True,
                    job_type=(str(item.get("job_type"))[:40] if item.get("job_type") else None),
                    description=_clean_html_text(item.get("description")),
                    posted_at=_parse_iso_datetime(item.get("publication_date")),
                    source_key=self.key,
                    is_direct_ats=False,
                )
            )
        return FetchResult(jobs=out, fetched_count=len(out))


class HimalayasAdapter(SourceAdapter):
    """Official Himalayas public API adapter."""

    key = "himalayas"
    kind = "aggregator_api"

    def __init__(self, http_client: Optional[PoliteHttpClient] = None) -> None:
        self._http = http_client or polite_client

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        url = "https://himalayas.app/jobs/api?limit=50"
        try:
            resp = self._http.get(url)
            if resp.status_code != 200:
                return FetchResult(error=f"HTTP {resp.status_code} from Himalayas")
            payload = resp.json()
        except Exception as exc:
            return FetchResult(error=str(exc))

        out: List[RawJob] = []
        for item in payload.get("jobs") or []:
            title = str(item.get("title") or "").strip()
            company = str(item.get("companyName") or "").strip()
            link = str(item.get("applicationLink") or item.get("guid") or "").strip()
            if not title or not company or not link:
                continue
            locs = item.get("locationRestrictions") or []
            location = ", ".join(str(x) for x in locs if x) if isinstance(locs, list) else str(locs or "Remote")
            out.append(
                RawJob(
                    title=title[:255],
                    company=company[:255],
                    canonical_url=link[:1000],
                    apply_url=link[:1000],
                    location=(location[:255] if location else "Remote"),
                    remote_flag=True,
                    job_type=(str(item.get("employmentType"))[:40] if item.get("employmentType") else None),
                    description=_clean_html_text(item.get("description") or item.get("excerpt")),
                    posted_at=_parse_iso_datetime(item.get("pubDate")),
                    source_key=self.key,
                    is_direct_ats=False,
                )
            )
        return FetchResult(jobs=out, fetched_count=len(out))
