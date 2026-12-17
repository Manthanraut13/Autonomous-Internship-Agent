"""
routers/preferences.py
----------------------
Per-user job search, score threshold, remote mode, and digest delivery preferences.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from db.database import get_db
from db.models import Source, User, UserPreference

router = APIRouter(prefix="/api", tags=["preferences"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _clean_str_list(values: List[str]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for raw in values:
        s = raw.strip()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s)
    return cleaned


def _validate_uuid_list(values: Optional[List[str]]) -> Optional[List[str]]:
    if values is None:
        return None
    seen = set()
    normalized: List[str] = []
    for raw in values:
        try:
            uid_str = str(uuid.UUID(str(raw).strip()))
        except ValueError as exc:
            raise ValueError(f"Invalid UUID: {raw}") from exc
        if uid_str not in seen:
            seen.add(uid_str)
            normalized.append(uid_str)
    return normalized


def _serialize_preferences(pref: Optional[UserPreference]) -> Dict[str, Any]:
    if pref is None:
        return {
            "job_types": [],
            "target_roles": [],
            "fields": [],
            "include_keywords": [],
            "exclude_keywords": [],
            "exclude_companies": [],
            "locations": [],
            "remote_mode": "any",
            "min_stipend": None,
            "max_age_days": 7,
            "min_quick_score": 40.0,
            "enabled_sources": [],
            "watchlist_company_ids": [],
            "muted_company_ids": [],
            "digest_mode": "both",
            "updated_at": None,
        }
    return {
        "job_types": list(pref.job_types or []),
        "target_roles": list(pref.target_roles or []),
        "fields": list(pref.fields or []),
        "include_keywords": list(pref.include_keywords or []),
        "exclude_keywords": list(pref.exclude_keywords or []),
        "exclude_companies": list(pref.exclude_companies or []),
        "locations": list(pref.locations or []),
        "remote_mode": pref.remote_mode or "any",
        "min_stipend": pref.min_stipend,
        "max_age_days": pref.max_age_days if pref.max_age_days is not None else 7,
        "min_quick_score": pref.min_quick_score if pref.min_quick_score is not None else 40.0,
        "enabled_sources": list(pref.enabled_sources or []),
        "watchlist_company_ids": list(pref.watchlist_company_ids or []),
        "muted_company_ids": list(pref.muted_company_ids or []),
        "digest_mode": pref.digest_mode or "both",
        "updated_at": pref.updated_at.isoformat() if pref.updated_at else None,
    }


class PreferencesUpdateRequest(BaseModel):
    job_types: Optional[List[str]] = None
    target_roles: Optional[List[str]] = None
    fields: Optional[List[str]] = None
    include_keywords: Optional[List[str]] = None
    exclude_keywords: Optional[List[str]] = None
    exclude_companies: Optional[List[str]] = None
    locations: Optional[List[str]] = None
    remote_mode: Optional[Literal["remote", "hybrid", "onsite", "any"]] = None
    min_stipend: Optional[int] = Field(default=None, ge=0)
    max_age_days: Optional[int] = Field(default=None, ge=1, le=365)
    min_quick_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    enabled_sources: Optional[List[str]] = None
    watchlist_company_ids: Optional[List[str]] = None
    muted_company_ids: Optional[List[str]] = None
    digest_mode: Optional[Literal["morning", "evening", "both", "off"]] = None

    @field_validator("remote_mode", "digest_mode", mode="before")
    @classmethod
    def _normalize_enum(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("watchlist_company_ids", "muted_company_ids")
    @classmethod
    def _check_uuids(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _validate_uuid_list(value)


@router.get("/preferences")
def get_preferences(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Fetch current user's preferences or safe defaults if unset."""
    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    return _serialize_preferences(pref)


def _validate_enabled_sources(db: Session, values: List[str]) -> List[str]:
    valid_keys = {
        k
        for (k,) in db.query(Source.key).filter(Source.key != "legacy_v2").all()
    }
    seen = set()
    cleaned: List[str] = []
    invalid: List[str] = []
    for raw in values:
        key = raw.strip()
        if not key:
            continue
        if key not in valid_keys:
            invalid.append(key)
        elif key not in seen:
            seen.add(key)
            cleaned.append(key)
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown or unsupported source(s): {', '.join(invalid)}",
        )
    return cleaned


@router.put("/preferences")
def update_preferences(
    payload: PreferencesUpdateRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Upsert current user's preferences with enum, range, and source validation."""
    fields_set = payload.model_fields_set
    validated_sources: Optional[List[str]] = None
    if "enabled_sources" in fields_set and payload.enabled_sources is not None:
        validated_sources = _validate_enabled_sources(db, payload.enabled_sources)

    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    if pref is None:
        pref = UserPreference(
            user_id=user.id,
            job_types=[],
            target_roles=[],
            fields=[],
            include_keywords=[],
            exclude_keywords=[],
            exclude_companies=[],
            locations=[],
            remote_mode="any",
            min_stipend=None,
            max_age_days=7,
            min_quick_score=40.0,
            enabled_sources=[],
            watchlist_company_ids=[],
            muted_company_ids=[],
            digest_mode="both",
        )
        db.add(pref)

    list_fields = (
        "job_types",
        "target_roles",
        "fields",
        "include_keywords",
        "exclude_keywords",
        "exclude_companies",
        "locations",
    )
    for fname in list_fields:
        val = getattr(payload, fname)
        if fname in fields_set and val is not None:
            setattr(pref, fname, _clean_str_list(val))

    if validated_sources is not None:
        pref.enabled_sources = validated_sources

    if "watchlist_company_ids" in fields_set and payload.watchlist_company_ids is not None:
        pref.watchlist_company_ids = payload.watchlist_company_ids
    if "muted_company_ids" in fields_set and payload.muted_company_ids is not None:
        pref.muted_company_ids = payload.muted_company_ids

    if "remote_mode" in fields_set and payload.remote_mode is not None:
        pref.remote_mode = payload.remote_mode
    if "digest_mode" in fields_set and payload.digest_mode is not None:
        pref.digest_mode = payload.digest_mode
    if "min_stipend" in fields_set:
        pref.min_stipend = payload.min_stipend
    if "max_age_days" in fields_set and payload.max_age_days is not None:
        pref.max_age_days = payload.max_age_days
    if "min_quick_score" in fields_set and payload.min_quick_score is not None:
        pref.min_quick_score = float(payload.min_quick_score)

    pref.updated_at = _utcnow()
    db.commit()
    db.refresh(pref)
    return _serialize_preferences(pref)
