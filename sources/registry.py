"""
sources/registry.py
-------------------
Adapter registry mapping `sources.key` to Phase 4 `SourceAdapter` implementations:
- 5 company-first ATS APIs: Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee
- Career-page JSON-LD extractor (`jsonld_careers`)
- 3 official aggregator APIs: Adzuna, Remotive, Himalayas
- Curated community feeds (`curated_feeds`)
"""

from __future__ import annotations

from typing import Dict, List, Optional

from sources.aggregators import AdzunaAdapter, HimalayasAdapter, RemotiveAdapter
from sources.ats_adapters import (
    AshbyAdapter,
    GreenhouseAdapter,
    LeverAdapter,
    RecruiteeAdapter,
    SmartRecruitersAdapter,
)
from sources.base import SourceAdapter
from sources.curated_feeds import CuratedFeedsAdapter
from sources.jsonld_adapter import JsonLdCareersAdapter

_ADAPTERS: Dict[str, SourceAdapter] = {}


def register_adapter(adapter: SourceAdapter) -> None:
    if not adapter.key:
        raise ValueError("SourceAdapter must define a non-empty key")
    _ADAPTERS[adapter.key] = adapter


def get_adapter(key: str) -> Optional[SourceAdapter]:
    return _ADAPTERS.get(key)


def list_adapters() -> List[SourceAdapter]:
    return list(_ADAPTERS.values())


def _register_defaults() -> None:
    register_adapter(GreenhouseAdapter())
    register_adapter(LeverAdapter())
    register_adapter(AshbyAdapter())
    register_adapter(SmartRecruitersAdapter())
    register_adapter(RecruiteeAdapter())
    register_adapter(JsonLdCareersAdapter())
    register_adapter(AdzunaAdapter())
    register_adapter(RemotiveAdapter())
    register_adapter(HimalayasAdapter())
    register_adapter(CuratedFeedsAdapter())


_register_defaults()
