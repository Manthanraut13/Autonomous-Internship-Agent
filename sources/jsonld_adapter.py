"""
sources/jsonld_adapter.py
-------------------------
Phase 4 Schema.org `JobPosting` JSON-LD career-page adapter (§7.1).
Honors `robots.txt` via `PoliteHttpClient.get(..., respect_robots=True)`.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from sources.ats_adapters import _clean_html_text, _coerce_uuid, _parse_iso_datetime
from sources.base import CompanyFetchOutcome, FetchResult, RawJob, SourceAdapter
from sources.http_client import PoliteHttpClient, polite_client

logger = logging.getLogger(__name__)


def _iter_jsonld_objects(node: Any) -> List[Dict[str, Any]]:
    """Flatten JSON-LD dict, list, or @graph structures into dicts."""
    out: List[Dict[str, Any]] = []
    if isinstance(node, dict):
        if "@graph" in node and isinstance(node["@graph"], list):
            for child in node["@graph"]:
                out.extend(_iter_jsonld_objects(child))
        else:
            out.append(node)
    elif isinstance(node, list):
        for item in node:
            out.extend(_iter_jsonld_objects(item))
    return out


def _is_job_posting(obj: Dict[str, Any]) -> bool:
    typ = obj.get("@type")
    if isinstance(typ, str):
        return typ.lower() == "jobposting"
    if isinstance(typ, list):
        return any(str(t).lower() == "jobposting" for t in typ)
    return False


def _extract_location(job_loc: Any) -> Optional[str]:
    if not job_loc:
        return None
    if isinstance(job_loc, list):
        locs = [_extract_location(item) for item in job_loc]
        return "; ".join(l for l in locs if l) or None
    if isinstance(job_loc, dict):
        addr = job_loc.get("address")
        if isinstance(addr, dict):
            parts = [
                addr.get("addressLocality"),
                addr.get("addressRegion"),
                addr.get("addressCountry"),
            ]
            joined = ", ".join(str(p).strip() for p in parts if p)
            if joined:
                return joined
        elif isinstance(addr, str) and addr.strip():
            return addr.strip()
        if job_loc.get("name"):
            return str(job_loc["name"]).strip()
    if isinstance(job_loc, str):
        return job_loc.strip() or None
    return None


def extract_job_postings_from_html(
    html_text: str,
    base_url: str,
    *,
    default_company: Optional[str] = None,
    company_id: Optional[uuid.UUID] = None,
    source_key: str = "jsonld_careers",
) -> List[RawJob]:
    """Parse all Schema.org JobPosting JSON-LD blocks from an HTML page."""
    if not html_text:
        return []
    soup = BeautifulSoup(html_text, "html.parser")
    scripts = soup.find_all("script", attrs={"type": lambda v: v and "ld+json" in v.lower()})

    jobs: List[RawJob] = []
    for script in scripts:
        raw_text = (script.string or script.get_text() or "").strip()
        if not raw_text:
            continue
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            continue

        for obj in _iter_jsonld_objects(parsed):
            if not _is_job_posting(obj):
                continue
            title = str(obj.get("title") or obj.get("name") or "").strip()
            if not title:
                continue

            raw_url = str(obj.get("url") or obj.get("sameAs") or base_url).strip()
            canonical_url = urljoin(base_url, raw_url)

            org = obj.get("hiringOrganization")
            if isinstance(org, dict):
                company = str(org.get("name") or default_company or "").strip()
            else:
                company = str(default_company or "").strip()
            if not company:
                continue

            location = _extract_location(obj.get("jobLocation"))
            loc_type = str(obj.get("jobLocationType") or "").upper()
            is_remote = loc_type == "TELECOMMUTE" or "remote" in (location or "").lower()

            emp_type = obj.get("employmentType")
            if isinstance(emp_type, list):
                emp_type = ", ".join(str(x) for x in emp_type if x)

            jobs.append(
                RawJob(
                    title=title[:255],
                    company=company[:255],
                    canonical_url=canonical_url[:1000],
                    apply_url=canonical_url[:1000],
                    location=(location[:255] if location else None),
                    remote_flag=is_remote,
                    job_type=(str(emp_type)[:40] if emp_type else None),
                    description=_clean_html_text(obj.get("description")),
                    posted_at=_parse_iso_datetime(obj.get("datePosted")),
                    source_key=source_key,
                    company_id=company_id,
                    is_direct_ats=True,
                )
            )
    return jobs


class JsonLdCareersAdapter(SourceAdapter):
    """Fetches company career pages with `ats_type == 'jsonld'` respecting robots.txt."""

    key = "jsonld_careers"
    kind = "jsonld"

    def __init__(self, http_client: Optional[PoliteHttpClient] = None) -> None:
        self._http = http_client or polite_client

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        matching = [
            c
            for c in companies
            if str(c.get("ats_type") or "").lower() == "jsonld" and c.get("careers_url")
        ]
        all_jobs: List[RawJob] = []
        outcomes: List[CompanyFetchOutcome] = []
        errors = 0

        for comp in matching:
            comp_id = _coerce_uuid(comp.get("id"))
            careers_url = str(comp["careers_url"]).strip()
            comp_name = str(comp.get("name") or "").strip() or None
            try:
                resp = self._http.get(careers_url, respect_robots=True)
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code} from {careers_url}")
                jobs = extract_job_postings_from_html(
                    resp.text,
                    resp.url or careers_url,
                    default_company=comp_name,
                    company_id=comp_id,
                    source_key=self.key,
                )
                all_jobs.extend(jobs)
                if comp_id is not None:
                    outcomes.append(
                        CompanyFetchOutcome(company_id=comp_id, success=True, job_count=len(jobs))
                    )
            except Exception as exc:
                errors += 1
                logger.warning("JSON-LD fetch failed for %s: %s", careers_url, exc)
                if comp_id is not None:
                    outcomes.append(
                        CompanyFetchOutcome(
                            company_id=comp_id,
                            success=False,
                            job_count=0,
                            error=str(exc),
                        )
                    )

        source_error = (
            f"All {len(matching)} JSON-LD career page fetches failed"
            if matching and errors == len(matching)
            else None
        )
        return FetchResult(
            jobs=all_jobs,
            fetched_count=len(all_jobs),
            error=source_error,
            company_outcomes=outcomes,
        )
