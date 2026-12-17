"""
sources/base.py
---------------
Uniform contract (`SourceAdapter`, `RawJob`, `FetchResult`) for all ATS,
aggregator, JSON-LD, and curated-feed ingestion adapters.
"""

from __future__ import annotations

import hashlib
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class RawJob:
    """Normalized job listing produced by a SourceAdapter before DB upsert."""

    title: str
    company: str
    canonical_url: str
    source_key: str
    apply_url: Optional[str] = None
    location: Optional[str] = None
    remote_flag: Optional[bool] = None
    job_type: Optional[str] = None
    description: Optional[str] = None
    posted_at: Optional[datetime] = None
    company_id: Optional[uuid.UUID] = None
    dedupe_key: Optional[str] = None
    is_direct_ats: bool = False

    def compute_dedupe_key(self) -> str:
        if self.dedupe_key:
            return self.dedupe_key
        raw = f"{self.title.strip().lower()}|{self.company.strip().lower()}|{self.canonical_url.strip()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:48]


@dataclass
class CompanyFetchOutcome:
    """Per-company outcome reported by ATS and JSON-LD adapters."""

    company_id: uuid.UUID
    success: bool
    job_count: int = 0
    error: Optional[str] = None


@dataclass
class FetchResult:
    """Result returned by a single SourceAdapter.fetch() invocation."""

    jobs: List[RawJob] = field(default_factory=list)
    fetched_count: int = 0
    error: Optional[str] = None
    company_outcomes: List[CompanyFetchOutcome] = field(default_factory=list)


class SourceAdapter(ABC):
    """Abstract base class for all v3 job ingestion adapters."""

    key: str = ""
    kind: str = ""  # 'ats_api' | 'jsonld' | 'aggregator_api' | 'feed'

    @abstractmethod
    def fetch(
        self,
        queries: List[str],
        companies: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> FetchResult:
        """Fetch raw jobs for the given search queries and/or company configs."""

    def health_probe(self) -> bool:
        """Lightweight probe to check if a tripped source has recovered."""
        return True
