"""
sources/ats_adapters.py
-----------------------
Phase 4 company-first ATS public API adapters (§7.1):
- Greenhouse (`ats_greenhouse`): unescapes HTML-escaped descriptions.
- Lever (`ats_lever`): converts epoch-millisecond `createdAt` timestamps.
- Ashby (`ats_ashby`): parses Ashby posting-api job boards.
- SmartRecruiters (`ats_smartrecruiters`): handles `totalFound: 0` and fetches
  posting details only for early-career candidates.
- Recruitee (`ats_recruitee`): handles DNS failures cleanly and normalizes
  Recruitee dates & employment types.
"""

from __future__ import annotations

import html
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from sources.base import CompanyFetchOutcome, FetchResult, RawJob, SourceAdapter
from sources.http_client import PoliteHttpClient, polite_client

logger = logging.getLogger(__name__)

_EARLY_CAREER_TITLE_RE = re.compile(
    r"\b(intern|internship|co-op|coop|trainee|apprentice|graduate|entry[\s\-]?level|junior|associate|fellow|fresher|campus)\b",
    re.IGNORECASE,
)


def _clean_html_text(raw_html: Optional[str]) -> Optional[str]:
    """Unescape HTML entities and strip markup to plain readable text."""
    if not raw_html:
        return None
    unescaped = html.unescape(str(raw_html))
    if "<" in unescaped and ">" in unescaped:
        soup = BeautifulSoup(unescaped, "html.parser")
        text = soup.get_text(separator="\n", strip=True)
    else:
        text = unescaped.strip()
    return text or None


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def _parse_epoch_ms(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    try:
        ms = float(value)
        if ms <= 0:
            return None
        return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OSError):
        return None


def _coerce_uuid(val: Any) -> Optional[uuid.UUID]:
    if isinstance(val, uuid.UUID):
        return val
    if not val:
        return None
    try:
        return uuid.UUID(str(val))
    except ValueError:
        return None


class _BaseAtsAdapter(SourceAdapter):
    """Shared per-company orchestration for ATS adapters."""

    kind = "ats_api"
    ats_type = ""

    def __init__(self, http_client: Optional[PoliteHttpClient] = None) -> None:
        self._http = http_client or polite_client

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        raise NotImplementedError

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        matching = [
            c
            for c in companies
            if str(c.get("ats_type") or "").lower() == self.ats_type and c.get("ats_slug")
        ]
        all_jobs: List[RawJob] = []
        outcomes: List[CompanyFetchOutcome] = []
        company_errors = 0

        for comp in matching:
            comp_id = _coerce_uuid(comp.get("id"))
            slug = str(comp["ats_slug"]).strip()
            try:
                jobs = self._fetch_company(comp)
                all_jobs.extend(jobs)
                if comp_id is not None:
                    outcomes.append(
                        CompanyFetchOutcome(
                            company_id=comp_id,
                            success=True,
                            job_count=len(jobs),
                        )
                    )
            except Exception as exc:
                company_errors += 1
                logger.warning("%s fetch failed for %s (%s): %s", self.key, slug, comp.get("name"), exc)
                if comp_id is not None:
                    outcomes.append(
                        CompanyFetchOutcome(
                            company_id=comp_id,
                            success=False,
                            job_count=0,
                            error=str(exc),
                        )
                    )

        # Only fail the entire source if every targeted company failed
        source_error: Optional[str] = None
        if matching and company_errors == len(matching):
            source_error = f"All {len(matching)} {self.ats_type} company fetches failed"

        return FetchResult(
            jobs=all_jobs,
            fetched_count=len(all_jobs),
            error=source_error,
            company_outcomes=outcomes,
        )


class GreenhouseAdapter(_BaseAtsAdapter):
    """https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"""

    key = "ats_greenhouse"
    ats_type = "greenhouse"

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        slug = str(comp["ats_slug"]).strip()
        company_name = str(comp.get("name") or slug).strip()
        comp_id = _coerce_uuid(comp.get("id"))
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
        resp = self._http.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from Greenhouse for {slug}")
        payload = resp.json()
        out: List[RawJob] = []
        for item in payload.get("jobs") or []:
            title = (item.get("title") or "").strip()
            link = (item.get("absolute_url") or "").strip()
            if not title or not link:
                continue
            loc_obj = item.get("location") or {}
            location = loc_obj.get("name") if isinstance(loc_obj, dict) else str(loc_obj or "")
            desc = _clean_html_text(item.get("content"))
            out.append(
                RawJob(
                    title=title[:255],
                    company=company_name[:255],
                    canonical_url=link[:1000],
                    apply_url=link[:1000],
                    location=(location[:255] if location else None),
                    remote_flag="remote" in (location or "").lower(),
                    job_type="internship" if _EARLY_CAREER_TITLE_RE.search(title) else None,
                    description=desc,
                    posted_at=_parse_iso_datetime(item.get("updated_at")),
                    source_key=self.key,
                    company_id=comp_id,
                    is_direct_ats=True,
                )
            )
        return out


class LeverAdapter(_BaseAtsAdapter):
    """https://api.lever.co/v0/postings/{company}?mode=json"""

    key = "ats_lever"
    ats_type = "lever"

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        slug = str(comp["ats_slug"]).strip()
        company_name = str(comp.get("name") or slug).strip()
        comp_id = _coerce_uuid(comp.get("id"))
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        resp = self._http.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from Lever for {slug}")
        items = resp.json()
        if not isinstance(items, list):
            return []
        out: List[RawJob] = []
        for item in items:
            title = (item.get("text") or "").strip()
            link = (item.get("hostedUrl") or item.get("applyUrl") or "").strip()
            if not title or not link:
                continue
            cats = item.get("categories") or {}
            location = cats.get("location") if isinstance(cats, dict) else None
            commitment = cats.get("commitment") if isinstance(cats, dict) else None
            workplace = str(item.get("workplaceType") or "").lower()
            desc = item.get("descriptionPlain") or _clean_html_text(item.get("description"))
            out.append(
                RawJob(
                    title=title[:255],
                    company=company_name[:255],
                    canonical_url=link[:1000],
                    apply_url=(item.get("applyUrl") or link)[:1000],
                    location=(location[:255] if location else None),
                    remote_flag=workplace == "remote" or "remote" in (location or "").lower(),
                    job_type=(commitment[:40] if commitment else None),
                    description=desc,
                    posted_at=_parse_epoch_ms(item.get("createdAt")),
                    source_key=self.key,
                    company_id=comp_id,
                    is_direct_ats=True,
                )
            )
        return out


class AshbyAdapter(_BaseAtsAdapter):
    """https://api.ashbyhq.com/posting-api/job-board/{board}"""

    key = "ats_ashby"
    ats_type = "ashby"

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        slug = str(comp["ats_slug"]).strip()
        company_name = str(comp.get("name") or slug).strip()
        comp_id = _coerce_uuid(comp.get("id"))
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        resp = self._http.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from Ashby for {slug}")
        payload = resp.json()
        out: List[RawJob] = []
        for item in payload.get("jobs") or []:
            title = (item.get("title") or "").strip()
            link = (item.get("jobUrl") or item.get("applyUrl") or "").strip()
            if not title or not link:
                continue
            location = item.get("location")
            is_remote = item.get("isRemote")
            if is_remote is None:
                is_remote = "remote" in str(location or "").lower()
            desc = item.get("descriptionPlain") or _clean_html_text(item.get("descriptionHtml"))
            out.append(
                RawJob(
                    title=title[:255],
                    company=company_name[:255],
                    canonical_url=link[:1000],
                    apply_url=(item.get("applyUrl") or link)[:1000],
                    location=(str(location)[:255] if location else None),
                    remote_flag=bool(is_remote),
                    job_type=(str(item.get("employmentType"))[:40] if item.get("employmentType") else None),
                    description=desc,
                    posted_at=_parse_iso_datetime(item.get("publishedAt")),
                    source_key=self.key,
                    company_id=comp_id,
                    is_direct_ats=True,
                )
            )
        return out


class SmartRecruitersAdapter(_BaseAtsAdapter):
    """https://api.smartrecruiters.com/v1/companies/{company}/postings"""

    key = "ats_smartrecruiters"
    ats_type = "smartrecruiters"

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        slug = str(comp["ats_slug"]).strip()
        company_name = str(comp.get("name") or slug).strip()
        comp_id = _coerce_uuid(comp.get("id"))
        base_url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
        resp = self._http.get(base_url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from SmartRecruiters for {slug}")
        payload = resp.json()
        # Quirk: SmartRecruiters returns 200 with totalFound: 0 for unknown companies
        content = payload.get("content") or []
        if int(payload.get("totalFound") or 0) == 0 and not content:
            return []

        out: List[RawJob] = []
        for item in content:
            title = (item.get("name") or "").strip()
            posting_id = str(item.get("id") or "").strip()
            if not title or not posting_id:
                continue
            loc = item.get("location") or {}
            city = loc.get("city") if isinstance(loc, dict) else None
            country = loc.get("country") if isinstance(loc, dict) else None
            location = ", ".join(p for p in (city, country) if p) or None
            is_remote = bool(loc.get("remote")) if isinstance(loc, dict) else False

            canonical_url = f"https://jobs.smartrecruiters.com/{slug}/{posting_id}"
            apply_url = canonical_url
            desc: Optional[str] = None

            # Fetch detail endpoint only for early-career postings (or small boards)
            if _EARLY_CAREER_TITLE_RE.search(title) or len(content) <= 10:
                try:
                    detail_resp = self._http.get(f"{base_url}/{posting_id}")
                    if detail_resp.status_code == 200:
                        detail = detail_resp.json()
                        apply_url = (detail.get("applyUrl") or canonical_url)[:1000]
                        canonical_url = (detail.get("postingUrl") or canonical_url)[:1000]
                        sections = (detail.get("jobAd") or {}).get("sections") or {}
                        parts = []
                        for sec_key in ("jobDescription", "qualifications", "additionalInformation"):
                            sec = sections.get(sec_key)
                            if isinstance(sec, dict) and sec.get("text"):
                                cleaned = _clean_html_text(sec["text"])
                                if cleaned:
                                    parts.append(cleaned)
                        if parts:
                            desc = "\n\n".join(parts)
                except Exception as exc:
                    logger.debug("SmartRecruiters detail fetch skipped for %s/%s: %s", slug, posting_id, exc)

            emp_type = None
            type_obj = item.get("typeOfEmployment")
            if isinstance(type_obj, dict):
                emp_type = type_obj.get("label") or type_obj.get("id")

            out.append(
                RawJob(
                    title=title[:255],
                    company=company_name[:255],
                    canonical_url=canonical_url[:1000],
                    apply_url=apply_url[:1000],
                    location=(location[:255] if location else None),
                    remote_flag=is_remote or "remote" in (location or "").lower(),
                    job_type=(str(emp_type)[:40] if emp_type else None),
                    description=desc,
                    posted_at=_parse_iso_datetime(item.get("releasedDate")),
                    source_key=self.key,
                    company_id=comp_id,
                    is_direct_ats=True,
                )
            )
        return out


class RecruiteeAdapter(_BaseAtsAdapter):
    """https://{company}.recruitee.com/api/offers/"""

    key = "ats_recruitee"
    ats_type = "recruitee"

    def _fetch_company(self, comp: Dict[str, Any]) -> List[RawJob]:
        slug = str(comp["ats_slug"]).strip()
        company_name = str(comp.get("name") or slug).strip()
        comp_id = _coerce_uuid(comp.get("id"))
        url = f"https://{slug}.recruitee.com/api/offers/"
        # Quirk: unknown Recruitee subdomains fail at DNS (TransportError)
        resp = self._http.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from Recruitee for {slug}")
        payload = resp.json()
        out: List[RawJob] = []
        for item in payload.get("offers") or []:
            title = (item.get("title") or "").strip()
            link = (item.get("careers_url") or item.get("url") or "").strip()
            if not title or not link:
                continue
            location = item.get("location") or item.get("city")
            is_remote = bool(item.get("remote")) or "remote" in str(location or "").lower()
            desc = _clean_html_text(item.get("description"))
            reqs = _clean_html_text(item.get("requirements"))
            if reqs:
                desc = f"{desc}\n\n{reqs}".strip() if desc else reqs
            emp_type = item.get("employment_type_code") or item.get("category_code")
            posted_at = _parse_iso_datetime(item.get("published_at") or item.get("created_at"))
            out.append(
                RawJob(
                    title=title[:255],
                    company=company_name[:255],
                    canonical_url=link[:1000],
                    apply_url=(item.get("careers_apply_url") or link)[:1000],
                    location=(str(location)[:255] if location else None),
                    remote_flag=is_remote,
                    job_type=(str(emp_type)[:40] if emp_type else None),
                    description=desc,
                    posted_at=posted_at,
                    source_key=self.key,
                    company_id=comp_id,
                    is_direct_ats=True,
                )
            )
        return out
