"""
sources/http_client.py
----------------------
Polite HTTP client for Phase 4 company-first ingestion and ATS detection.

Implements §7.5 polite fetching rules:
- Descriptive User-Agent with project/contact identifier.
- Per-host rate limiting (default <= 1 req/sec per host).
- Conditional requests (ETag / If-Modified-Since) with in-memory body cache.
- Exponential backoff retries ONLY on 429 and 5xx responses.
- `robots.txt` compliance checker for HTML/JSON-LD career-page fetches.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def build_user_agent(contact: Optional[str] = None) -> str:
    """Build a descriptive User-Agent string with a contact email or URL."""
    resolved = (contact or "").strip()
    if not resolved:
        try:
            from config.settings import settings

            resolved = (settings.user_agent_contact or "").strip()
        except Exception:
            resolved = ""
    if not resolved:
        resolved = "https://github.com/Manthanraut13/Autonomous-Internship-Agent"
    return f"AutonomousInternshipAgent/3.0 (+{resolved})"


@dataclass
class HttpResponseData:
    """Normalized HTTP response returned by PoliteHttpClient."""

    status_code: int
    text: str
    url: str
    headers: Dict[str, str]
    from_cache: bool = False

    def json(self) -> Any:
        import json

        return json.loads(self.text)


class PoliteHttpClient:
    """Thread-safe polite HTTP client with per-host pacing, ETag cache, and robots.txt."""

    def __init__(
        self,
        *,
        min_interval_per_host: float = 1.0,
        timeout: float = 15.0,
        max_retries: int = 2,
        backoff_base: float = 0.5,
        user_agent: Optional[str] = None,
        client_factory: Optional[Callable[[], httpx.Client]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_per_host = max(0.0, float(min_interval_per_host))
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = float(backoff_base)
        self.user_agent = user_agent or build_user_agent()
        self._client_factory = client_factory
        self._sleep = sleep_fn

        self._lock = threading.Lock()
        self._last_request_by_host: Dict[str, float] = {}
        self._conditional_cache: Dict[str, Dict[str, str]] = {}
        self._robots_cache: Dict[str, RobotFileParser] = {}

    def _get_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.Client(timeout=self.timeout, follow_redirects=True)

    def _pace_host(self, host: str) -> None:
        if self.min_interval_per_host <= 0 or not host:
            return
        with self._lock:
            now = time.monotonic()
            last = self._last_request_by_host.get(host)
            wait = (last + self.min_interval_per_host) - now if last is not None else 0.0
            if wait > 0:
                # Release lock while sleeping so other hosts proceed concurrently
                pass
            else:
                self._last_request_by_host[host] = now
                return
        self._sleep(wait)
        with self._lock:
            self._last_request_by_host[host] = time.monotonic()

    def is_allowed_by_robots(self, url: str) -> bool:
        """Return True if robots.txt allows fetching `url` for our User-Agent."""
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}"

        with self._lock:
            rp = self._robots_cache.get(origin)

        if rp is None:
            robots_url = f"{origin}/robots.txt"
            rp = RobotFileParser()
            rp.set_url(robots_url)
            try:
                resp = self.get(robots_url, respect_robots=False, use_cache=False)
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                elif resp.status_code in (401, 403):
                    # Explicitly disallowed at root if robots.txt itself is forbidden
                    rp.parse(["User-agent: *", "Disallow: /"])
                else:
                    # 404 or other non-200 -> allow by default
                    rp.parse([])
            except Exception as exc:
                logger.debug("robots.txt fetch failed for %s (%s); allowing", origin, exc)
                rp.parse([])

            with self._lock:
                self._robots_cache[origin] = rp

        return rp.can_fetch(self.user_agent, url)

    def get(
        self,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        respect_robots: bool = False,
        use_cache: bool = True,
        timeout: Optional[float] = None,
    ) -> HttpResponseData:
        """Perform a polite GET request with pacing, conditional headers, and 429/5xx retries."""
        if respect_robots and not self.is_allowed_by_robots(url):
            raise PermissionError(f"Blocked by robots.txt: {url}")

        parsed = urlparse(url)
        host = (parsed.netloc or "").lower()

        req_headers: Dict[str, str] = {"User-Agent": self.user_agent}
        if headers:
            req_headers.update(headers)

        cached_entry: Optional[Dict[str, str]] = None
        if use_cache:
            with self._lock:
                cached_entry = self._conditional_cache.get(url)
            if cached_entry:
                if cached_entry.get("etag"):
                    req_headers["If-None-Match"] = cached_entry["etag"]
                if cached_entry.get("last_modified"):
                    req_headers["If-Modified-Since"] = cached_entry["last_modified"]

        last_exc: Optional[Exception] = None
        with self._get_client() as client:
            for attempt in range(self.max_retries + 1):
                self._pace_host(host)
                try:
                    resp = client.get(
                        url,
                        headers=req_headers,
                        timeout=timeout or self.timeout,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt < self.max_retries:
                        self._sleep(self.backoff_base * (2**attempt))
                        continue
                    raise

                if resp.status_code == 304 and cached_entry is not None:
                    return HttpResponseData(
                        status_code=200,
                        text=cached_entry["body"],
                        url=str(resp.url),
                        headers=dict(resp.headers),
                        from_cache=True,
                    )

                if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    retry_after = resp.headers.get("Retry-After", "").strip()
                    if retry_after.isdigit():
                        delay = min(float(retry_after), 10.0)
                    else:
                        delay = self.backoff_base * (2**attempt)
                    self._sleep(delay)
                    continue

                data = HttpResponseData(
                    status_code=resp.status_code,
                    text=resp.text,
                    url=str(resp.url),
                    headers=dict(resp.headers),
                    from_cache=False,
                )
                if use_cache and resp.status_code == 200:
                    etag = resp.headers.get("ETag") or resp.headers.get("etag")
                    last_mod = resp.headers.get("Last-Modified") or resp.headers.get("last-modified")
                    if etag or last_mod:
                        with self._lock:
                            self._conditional_cache[url] = {
                                "etag": etag or "",
                                "last_modified": last_mod or "",
                                "body": resp.text,
                            }
                return data

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Failed to fetch {url}")


def _default_min_interval() -> float:
    return 0.0 if os.getenv("TESTING") == "1" else 1.0


polite_client = PoliteHttpClient(min_interval_per_host=_default_min_interval())
