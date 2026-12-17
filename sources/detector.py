"""
sources/detector.py
-------------------
Phase 4 ATS auto-detector & false-positive verifier (§7.2).

Fetches a company's careers URL (honoring robots.txt), scans HTML for
Greenhouse, Lever, Ashby, SmartRecruiters, and Recruitee signatures, probes
the derived ATS endpoint to reject false positives, and falls back to
Schema.org `JobPosting` JSON-LD detection before marking `unsupported`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional, Tuple
from urllib.parse import urlparse

from sources.http_client import PoliteHttpClient, polite_client
from sources.jsonld_adapter import extract_job_postings_from_html

logger = logging.getLogger(__name__)

BLOCKLISTED_DOMAINS = {
    "linkedin.com",
    "www.linkedin.com",
    "indeed.com",
    "www.indeed.com",
    "wellfound.com",
    "www.wellfound.com",
    "angel.co",
    "glassdoor.com",
    "www.glassdoor.com",
    "localhost",
    "127.0.0.1",
}

_ATS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "greenhouse",
        re.compile(
            r"https?://(?:boards(?:-api)?\.greenhouse\.io(?:/v1/boards)?|job-boards\.greenhouse\.io)/([a-zA-Z0-9_-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "lever",
        re.compile(
            r"https?://(?:jobs\.lever\.co|api\.lever\.co/v0/postings)/([a-zA-Z0-9_.-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "ashby",
        re.compile(
            r"https?://(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([a-zA-Z0-9_.-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "smartrecruiters",
        re.compile(
            r"https?://(?:jobs|careers|api)\.smartrecruiters\.com(?:/v1/companies)?/([a-zA-Z0-9_.-]+)",
            re.IGNORECASE,
        ),
    ),
    (
        "recruitee",
        re.compile(
            r"https?://([a-zA-Z0-9-]+)\.recruitee\.com",
            re.IGNORECASE,
        ),
    ),
]

_IGNORED_SLUGS = {"embed", "v1", "v0", "api", "postings", "boards", "www", "jobs", "careers"}


@dataclass
class DetectionResult:
    """Result of probing a company name or careers URL."""

    name: str
    domain: Optional[str]
    careers_url: Optional[str]
    ats_type: Optional[str] = None
    ats_slug: Optional[str] = None
    status: str = "unsupported"  # 'verified' | 'unsupported'
    job_count: int = 0
    is_blocklisted: bool = False
    reason: Optional[str] = None


def is_blocklisted_domain(domain: Optional[str]) -> bool:
    if not domain:
        return False
    host = domain.lower().strip().split(":")[0]
    return host in BLOCKLISTED_DOMAINS or any(host.endswith(f".{b}") for b in BLOCKLISTED_DOMAINS)


def extract_domain(url: str) -> Optional[str]:
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower().strip()
    if host.startswith("www."):
        host = host[4:]
    return host or None


def detect_ats_from_html(html_text: str, page_url: str = "") -> Optional[Tuple[str, str]]:
    """Return `(ats_type, ats_slug)` if a known ATS URL/embed is found."""
    combined = f"{page_url}\n{html_text or ''}"
    for ats_type, pattern in _ATS_PATTERNS:
        for match in pattern.finditer(combined):
            slug = match.group(1).strip().rstrip("/")
            if slug and slug.lower() not in _IGNORED_SLUGS:
                return ats_type, slug
    return None


def probe_ats_endpoint(
    ats_type: str,
    slug: str,
    http_client: Optional[PoliteHttpClient] = None,
) -> Tuple[bool, int]:
    """Probe the public ATS JSON endpoint to reject false positives (§7.2)."""
    client = http_client or polite_client
    ats = ats_type.lower().strip()
    try:
        if ats == "greenhouse":
            resp = client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
            if resp.status_code == 200:
                jobs = resp.json().get("jobs")
                if isinstance(jobs, list):
                    return True, len(jobs)
        elif ats == "lever":
            resp = client.get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
            if resp.status_code == 200:
                items = resp.json()
                if isinstance(items, list):
                    return True, len(items)
        elif ats == "ashby":
            resp = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
            if resp.status_code == 200:
                jobs = resp.json().get("jobs")
                if isinstance(jobs, list):
                    return True, len(jobs)
        elif ats == "smartrecruiters":
            resp = client.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings")
            if resp.status_code == 200:
                payload = resp.json()
                total = int(payload.get("totalFound") or 0)
                if total > 0:
                    return True, total
        elif ats == "recruitee":
            resp = client.get(f"https://{slug}.recruitee.com/api/offers/")
            if resp.status_code == 200:
                offers = resp.json().get("offers")
                if isinstance(offers, list):
                    return True, len(offers)
    except Exception as exc:
        logger.debug("ATS probe failed for %s/%s: %s", ats_type, slug, exc)
    return False, 0


def detect_company_ats(
    name_or_url: str,
    *,
    company_name: Optional[str] = None,
    http_client: Optional[PoliteHttpClient] = None,
) -> DetectionResult:
    """Detect and verify a company's ATS or JSON-LD career page."""
    raw = (name_or_url or "").strip()
    client = http_client or polite_client

    if not raw:
        return DetectionResult(name="", domain=None, careers_url=None, reason="Empty input")

    if raw.startswith(("http://", "https://")):
        careers_url = raw
        domain = extract_domain(careers_url)
        derived_name = (company_name or (domain or raw).split(".")[0].title()).strip()
    elif "." in raw and " " not in raw:
        careers_url = f"https://{raw}/careers"
        domain = extract_domain(careers_url)
        derived_name = (company_name or (domain or raw).split(".")[0].title()).strip()
    else:
        slug = re.sub(r"[^a-z0-9]+", "", raw.lower())
        careers_url = f"https://{slug}.com/careers" if slug else None
        domain = f"{slug}.com" if slug else None
        derived_name = (company_name or raw).strip()

    if is_blocklisted_domain(domain):
        return DetectionResult(
            name=derived_name,
            domain=domain,
            careers_url=careers_url,
            status="unsupported",
            is_blocklisted=True,
            reason="Blocklisted consumer job board domain",
        )

    # Check if the URL itself is already a direct ATS URL
    direct = detect_ats_from_html("", careers_url or "")
    if direct:
        ats_type, ats_slug = direct
        ok, count = probe_ats_endpoint(ats_type, ats_slug, http_client=client)
        if ok:
            return DetectionResult(
                name=derived_name,
                domain=domain,
                careers_url=careers_url,
                ats_type=ats_type,
                ats_slug=ats_slug,
                status="verified",
                job_count=count,
            )

    # Fetch careers page HTML (respecting robots.txt)
    if careers_url:
        try:
            resp = client.get(careers_url, respect_robots=True)
            if resp.status_code == 200:
                found = detect_ats_from_html(resp.text, resp.url or careers_url)
                if found:
                    ats_type, ats_slug = found
                    ok, count = probe_ats_endpoint(ats_type, ats_slug, http_client=client)
                    if ok:
                        return DetectionResult(
                            name=derived_name,
                            domain=domain,
                            careers_url=resp.url or careers_url,
                            ats_type=ats_type,
                            ats_slug=ats_slug,
                            status="verified",
                            job_count=count,
                        )
                # Fallback: JSON-LD JobPosting markup
                jsonld_jobs = extract_job_postings_from_html(
                    resp.text,
                    resp.url or careers_url,
                    default_company=derived_name,
                )
                if jsonld_jobs:
                    return DetectionResult(
                        name=derived_name,
                        domain=domain,
                        careers_url=resp.url or careers_url,
                        ats_type="jsonld",
                        ats_slug=domain,
                        status="verified",
                        job_count=len(jsonld_jobs),
                    )
        except Exception as exc:
            logger.debug("Careers page fetch failed for %s: %s", careers_url, exc)
            return DetectionResult(
                name=derived_name,
                domain=domain,
                careers_url=careers_url,
                status="unsupported",
                reason=str(exc),
            )

    return DetectionResult(
        name=derived_name,
        domain=domain,
        careers_url=careers_url,
        status="unsupported",
        reason="No supported ATS or JSON-LD JobPosting markup detected",
    )
