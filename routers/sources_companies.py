"""
routers/sources_companies.py
----------------------------
Phase 3 user endpoints for viewing non-legacy sources, choosing enabled sources,
browsing/searching companies, and managing company watchlists/mutes.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from db.database import get_db
from db.models import Company, CompanySuggestion, Source, User, UserPreference
from sources.detector import detect_company_ats, extract_domain

router = APIRouter(prefix="/api", tags=["sources", "companies"])

ATS_TO_SOURCE_KEY = {
    "greenhouse": "ats_greenhouse",
    "lever": "ats_lever",
    "ashby": "ats_ashby",
    "smartrecruiters": "ats_smartrecruiters",
    "recruitee": "ats_recruitee",
    "jsonld": "jsonld_careers",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_or_create_pref(db: Session, user_id: uuid.UUID) -> UserPreference:
    pref = db.query(UserPreference).filter(UserPreference.user_id == user_id).first()
    if pref is None:
        pref = UserPreference(
            user_id=user_id,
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
    return pref


def _validate_uuid_list(values: List[str]) -> List[str]:
    seen = set()
    normalized: List[str] = []
    for raw in values:
        try:
            uid_str = str(uuid.UUID(str(raw).strip()))
        except ValueError as exc:
            raise ValueError(f"Invalid company UUID: {raw}") from exc
        if uid_str not in seen:
            seen.add(uid_str)
            normalized.append(uid_str)
    return normalized


class SourcesUpdateRequest(BaseModel):
    enabled_sources: List[str]


class WatchlistUpdateRequest(BaseModel):
    watchlist_company_ids: List[str]
    muted_company_ids: Optional[List[str]] = None

    @field_validator("watchlist_company_ids")
    @classmethod
    def _validate_watchlist(cls, value: List[str]) -> List[str]:
        return _validate_uuid_list(value)

    @field_validator("muted_company_ids")
    @classmethod
    def _validate_muted(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return _validate_uuid_list(value)


class CompanySuggestRequest(BaseModel):
    name_or_url: str = Field(..., min_length=2, max_length=500)


DAILY_SUGGESTION_LIMIT = 5


@router.get("/sources")
def list_sources(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """List all non-legacy sources with verified company counts and user selection."""
    sources = (
        db.query(Source)
        .filter(Source.key != "legacy_v2")
        .order_by(Source.key.asc())
        .all()
    )

    ats_counts_rows = (
        db.query(Company.ats_type, func.count(Company.id))
        .filter(Company.status == "verified", Company.ats_type.is_not(None))
        .group_by(Company.ats_type)
        .all()
    )
    source_company_counts: Dict[str, int] = {}
    for ats_type, count in ats_counts_rows:
        source_key = ATS_TO_SOURCE_KEY.get(str(ats_type).lower())
        if source_key:
            source_company_counts[source_key] = source_company_counts.get(source_key, 0) + int(count or 0)

    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    enabled_sources = list(pref.enabled_sources or []) if pref else []

    items = [
        {
            "key": src.key,
            "display_name": src.display_name,
            "kind": src.kind,
            "globally_enabled": bool(src.globally_enabled),
            "status": src.status,
            "avg_yield": float(src.avg_yield or 0.0),
            "last_success_at": src.last_success_at.isoformat() if src.last_success_at else None,
            "company_count": source_company_counts.get(src.key, 0),
        }
        for src in sources
    ]
    return {"sources": items, "enabled_sources": enabled_sources}


@router.put("/preferences/sources")
def update_preferred_sources(
    payload: SourcesUpdateRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Update the user's enabled sources validated against non-legacy Source keys."""
    valid_keys = {
        k
        for (k,) in db.query(Source.key).filter(Source.key != "legacy_v2").all()
    }

    seen = set()
    cleaned: List[str] = []
    invalid: List[str] = []
    for raw in payload.enabled_sources:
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

    pref = _get_or_create_pref(db, user.id)
    pref.enabled_sources = cleaned
    pref.updated_at = _utcnow()
    db.commit()
    db.refresh(pref)
    return {"enabled_sources": list(pref.enabled_sources or [])}


@router.get("/companies")
def list_companies(
    q: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    ats_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """List and search companies with user's watchlist and muted company IDs."""
    query = db.query(Company)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(Company.name.ilike(pattern), Company.domain.ilike(pattern)))
    if status_filter and status_filter.strip():
        query = query.filter(Company.status == status_filter.strip())
    if ats_type and ats_type.strip():
        query = query.filter(Company.ats_type == ats_type.strip())

    total = query.count()
    companies = query.order_by(Company.name.asc()).offset(offset).limit(limit).all()

    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    watchlist_ids = list(pref.watchlist_company_ids or []) if pref else []
    muted_ids = list(pref.muted_company_ids or []) if pref else []

    items = [
        {
            "id": str(comp.id),
            "name": comp.name,
            "domain": comp.domain,
            "careers_url": comp.careers_url,
            "ats_type": comp.ats_type,
            "status": comp.status,
            "tags": comp.tags if comp.tags is not None else [],
            "last_job_count": int(comp.last_job_count or 0),
        }
        for comp in companies
    ]
    return {
        "items": items,
        "total": total,
        "watchlist_company_ids": watchlist_ids,
        "muted_company_ids": muted_ids,
    }


@router.put("/watchlist")
def update_watchlist(
    payload: WatchlistUpdateRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Update the user's watchlisted and muted company UUIDs."""
    pref = _get_or_create_pref(db, user.id)
    pref.watchlist_company_ids = payload.watchlist_company_ids
    if payload.muted_company_ids is not None:
        pref.muted_company_ids = payload.muted_company_ids
    pref.updated_at = _utcnow()
    db.commit()
    db.refresh(pref)
    return {
        "watchlist_company_ids": list(pref.watchlist_company_ids or []),
        "muted_company_ids": list(pref.muted_company_ids or []),
    }


def _serialize_company(comp: Company) -> Dict[str, Any]:
    return {
        "id": str(comp.id),
        "name": comp.name,
        "domain": comp.domain,
        "careers_url": comp.careers_url,
        "ats_type": comp.ats_type,
        "status": comp.status,
        "tags": comp.tags if comp.tags is not None else [],
        "last_job_count": int(comp.last_job_count or 0),
    }


@router.post("/companies/suggest")
def suggest_company(
    payload: CompanySuggestRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Suggest a company (max 5/day); auto-approves verified non-blocklisted ATS/JSON-LD."""
    raw = payload.name_or_url.strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company name or URL is required.")

    now = _utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_count = (
        db.query(CompanySuggestion)
        .filter(
            CompanySuggestion.user_id == user.id,
            CompanySuggestion.created_at >= day_start,
        )
        .count()
    )
    if today_count >= DAILY_SUGGESTION_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily limit of {DAILY_SUGGESTION_LIMIT} company suggestions reached. Try again tomorrow.",
        )

    domain = extract_domain(raw) if raw.startswith(("http://", "https://")) else None
    existing = None
    if domain:
        existing = db.query(Company).filter(Company.domain == domain).first()
    if existing is None:
        existing = db.query(Company).filter(Company.name.ilike(raw)).first()

    if existing is not None:
        suggestion = CompanySuggestion(
            id=uuid.uuid4(),
            user_id=user.id,
            name_or_url=raw,
            status="duplicate",
            detected_company_id=existing.id,
        )
        db.add(suggestion)
        db.commit()
        return {
            "id": str(suggestion.id),
            "status": "duplicate",
            "company": _serialize_company(existing),
            "reason": "This company is already in the registry.",
        }

    det = detect_company_ats(raw)
    if det.status == "verified" and not det.is_blocklisted:
        comp = Company(
            id=uuid.uuid4(),
            name=(det.name or raw)[:255],
            domain=(det.domain[:255] if det.domain else None),
            careers_url=(det.careers_url[:1000] if det.careers_url else None),
            ats_type=det.ats_type,
            ats_slug=det.ats_slug,
            status="verified",
            added_by="user",
            tags=[],
            last_job_count=det.job_count,
        )
        db.add(comp)
        db.flush()
        suggestion = CompanySuggestion(
            id=uuid.uuid4(),
            user_id=user.id,
            name_or_url=raw,
            status="approved",
            detected_company_id=comp.id,
        )
        db.add(suggestion)
        db.commit()
        return {
            "id": str(suggestion.id),
            "status": "approved",
            "company": _serialize_company(comp),
            "reason": f"Verified via {det.ats_type} ({det.job_count} openings found).",
        }

    suggestion = CompanySuggestion(
        id=uuid.uuid4(),
        user_id=user.id,
        name_or_url=raw,
        status="open",
        detected_company_id=None,
    )
    db.add(suggestion)
    db.commit()
    return {
        "id": str(suggestion.id),
        "status": "open",
        "company": None,
        "reason": det.reason or "Queued for admin review.",
    }
