"""Modular job-source adapters and health tracking (v3)."""

from sources.base import FetchResult, RawJob, SourceAdapter
from sources.registry import get_adapter, list_adapters, register_adapter

__all__ = [
    "RawJob",
    "FetchResult",
    "SourceAdapter",
    "get_adapter",
    "list_adapters",
    "register_adapter",
]
