"""
sources/curated_feeds.py
------------------------
Phase 4 curated community internship feeds adapter (§7.1).
Supports RSS/Atom XML feeds and Markdown link/table lists, returning RawJob
listings and extracting candidate company URLs for ATS auto-detection.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

from sources.ats_adapters import _clean_html_text, _parse_iso_datetime
from sources.base import FetchResult, RawJob, SourceAdapter
from sources.http_client import PoliteHttpClient, polite_client

logger = logging.getLogger(__name__)

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def parse_rss_or_atom(xml_text: str, source_key: str = "curated_feeds") -> List[RawJob]:
    """Parse RSS 2.0 or Atom XML feed entries into RawJob instances."""
    if not xml_text or "<" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    jobs: List[RawJob] = []
    # RSS 2.0 <channel><item>
    for item in root.findall(".//item"):
        raw_title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not raw_title or not link:
            continue
        company, title = _split_company_title(raw_title)
        desc = _clean_html_text(item.findtext("description"))
        jobs.append(
            RawJob(
                title=title[:255],
                company=company[:255],
                canonical_url=link[:1000],
                apply_url=link[:1000],
                description=desc,
                posted_at=_parse_iso_datetime(item.findtext("pubDate")),
                source_key=source_key,
                is_direct_ats=False,
            )
        )

    # Atom <entry>
    atom_ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", atom_ns) + root.findall(".//entry"):
        raw_title = (
            entry.findtext("atom:title", default="", namespaces=atom_ns)
            or entry.findtext("title")
            or ""
        ).strip()
        link_el = entry.find("atom:link", atom_ns) or entry.find("link")
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        if not raw_title or not link:
            continue
        company, title = _split_company_title(raw_title)
        summary = entry.findtext("atom:summary", default="", namespaces=atom_ns) or entry.findtext("summary")
        jobs.append(
            RawJob(
                title=title[:255],
                company=company[:255],
                canonical_url=link[:1000],
                apply_url=link[:1000],
                description=_clean_html_text(summary),
                source_key=source_key,
                is_direct_ats=False,
            )
        )
    return jobs


def parse_markdown_feed(md_text: str, source_key: str = "curated_feeds") -> List[RawJob]:
    """Parse Markdown bullet or table rows containing `[Title](url)` links."""
    jobs: List[RawJob] = []
    for line in (md_text or "").splitlines():
        match = _MD_LINK_RE.search(line)
        if not match:
            continue
        raw_title = match.group(1).strip()
        link = match.group(2).strip()
        if raw_title.lower() in {"apply", "link", "careers", "website"} and "|" in line:
            cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
            company = re.sub(r"[*_`]", "", cells[0]) if cells else "Unknown"
            title = re.sub(r"[*_`]", "", cells[1]) if len(cells) > 1 else raw_title
        else:
            company, title = _split_company_title(raw_title)
        jobs.append(
            RawJob(
                title=title[:255],
                company=company[:255],
                canonical_url=link[:1000],
                apply_url=link[:1000],
                source_key=source_key,
                is_direct_ats=False,
            )
        )
    return jobs


def _split_company_title(raw_title: str) -> Tuple[str, str]:
    for sep in (" — ", " - ", " @ ", ": "):
        if sep in raw_title:
            left, right = raw_title.split(sep, 1)
            if left.strip() and right.strip():
                if sep == " @ ":
                    return right.strip(), left.strip()
                return left.strip(), right.strip()
    return "Community Lead", raw_title.strip()


class CuratedFeedsAdapter(SourceAdapter):
    """Fetches configured RSS/Atom/Markdown curated internship feeds."""

    key = "curated_feeds"
    kind = "feed"

    def __init__(
        self,
        feed_urls: Optional[List[str]] = None,
        http_client: Optional[PoliteHttpClient] = None,
    ) -> None:
        self._feed_urls = list(feed_urls or [])
        self._http = http_client or polite_client

    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        urls = list(kwargs.get("feed_urls") or self._feed_urls)
        if not urls:
            return FetchResult(jobs=[], fetched_count=0)

        all_jobs: List[RawJob] = []
        errors = 0
        for url in urls:
            try:
                resp = self._http.get(url)
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code} from feed {url}")
                text = resp.text.lstrip()
                if text.startswith("<"):
                    all_jobs.extend(parse_rss_or_atom(text, source_key=self.key))
                else:
                    all_jobs.extend(parse_markdown_feed(text, source_key=self.key))
            except Exception as exc:
                errors += 1
                logger.warning("Curated feed fetch failed for %s: %s", url, exc)

        if errors == len(urls) and not all_jobs:
            return FetchResult(error="All curated feed fetches failed")
        return FetchResult(jobs=all_jobs, fetched_count=len(all_jobs))
