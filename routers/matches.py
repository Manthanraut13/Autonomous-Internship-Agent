"""
routers/matches.py
------------------
Per-user matches inbox, match detail with digest click-through tracking,
and Kanban application status updates.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from db.database import get_db
from db.models import Job, JobFact, Notification, User, UserJobMatch

router = APIRouter(prefix="/api", tags=["matches"])

VALID_MATCH_STATUSES = {
    "new",
    "saved",
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "archived",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compute_next_run_eta(now_utc: Optional[datetime] = None) -> str:
    """Return next scheduled 03:30 UTC or 15:30 UTC cron run timestamp in ISO-8601 UTC."""
    current = now_utc or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    today = current.date()
    candidates = [
        datetime(today.year, today.month, today.day, 3, 30, 0, tzinfo=timezone.utc),
        datetime(today.year, today.month, today.day, 15, 30, 0, tzinfo=timezone.utc),
        datetime(today.year, today.month, today.day, 3, 30, 0, tzinfo=timezone.utc) + timedelta(days=1),
    ]
    for cand in candidates:
        if cand > current:
            return cand.strftime("%Y-%m-%dT%H:%M:%SZ")
    return candidates[-1].strftime("%Y-%m-%dT%H:%M:%SZ")


def _serialize_match(
    match: UserJobMatch,
    job: Job,
    fact: Optional[JobFact],
    *,
    include_description: bool = False,
) -> Dict[str, Any]:
    job_payload: Dict[str, Any] = {
        "id": str(job.id),
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "remote_flag": job.remote_flag,
        "job_type": job.job_type,
        "canonical_url": job.canonical_url,
        "apply_url": job.apply_url,
        "source_key": job.source_key,
        "sources": list(job.sources or [job.source_key]),
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
    }
    if include_description:
        job_payload["description"] = job.description

    fact_payload = (
        {
            "required_skills": list(fact.required_skills or []),
            "seniority": fact.seniority,
            "domain": fact.domain,
            "summary": fact.summary,
        }
        if fact is not None
        else None
    )

    return {
        "id": str(match.id),
        "job_id": str(match.job_id),
        "quick_score": float(match.quick_score or 0.0),
        "ai_score": float(match.ai_score) if match.ai_score is not None else None,
        "effective_score": float(match.ai_score if match.ai_score is not None else (match.quick_score or 0.0)),
        "score_type": "ai" if match.ai_score is not None else "quick",
        "ai_reasoning": match.ai_reasoning,
        "key_matches": list(match.key_matches or []),
        "status": match.status,
        "seen_at": match.seen_at.isoformat() if match.seen_at else None,
        "notified_at": match.notified_at.isoformat() if match.notified_at else None,
        "created_at": match.created_at.isoformat() if match.created_at else _utcnow().isoformat(),
        "job": job_payload,
        "job_facts": fact_payload,
    }


def _parse_uuid_or_404(raw_id: str, detail: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail) from exc


class MatchStatusUpdate(BaseModel):
    status: Literal["new", "saved", "applied", "interviewing", "offer", "rejected", "archived"]


@router.get("/matches")
def list_matches(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    source: Optional[str] = Query(default=None),
    min_score: Optional[float] = Query(default=None, ge=0.0, le=100.0),
    q: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    score_type: Optional[str] = Query(default=None),
    sort: str = Query(default="score"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """List paginated, filtered, and sorted matches scoped strictly to current_user.id."""
    if status_filter is not None and status_filter not in VALID_MATCH_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid match status filter: {status_filter}",
        )
    if score_type is not None and score_type not in ("ai", "quick"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="score_type must be 'ai' or 'quick'",
        )
    if sort not in ("score", "date"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sort must be 'score' or 'date'",
        )

    base = (
        db.query(UserJobMatch, Job, JobFact)
        .join(Job, Job.id == UserJobMatch.job_id)
        .outerjoin(JobFact, JobFact.job_id == Job.id)
        .filter(UserJobMatch.user_id == user.id)
    )

    if status_filter is not None:
        base = base.filter(UserJobMatch.status == status_filter)
    if source and source.strip():
        base = base.filter(Job.source_key == source.strip())
    if min_score is not None:
        base = base.filter(func.coalesce(UserJobMatch.ai_score, UserJobMatch.quick_score) >= min_score)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        base = base.filter(
            or_(
                Job.title.ilike(pattern),
                Job.company.ilike(pattern),
                Job.location.ilike(pattern),
            )
        )
    if days is not None:
        cutoff = _utcnow() - timedelta(days=days)
        base = base.filter(func.coalesce(Job.posted_at, UserJobMatch.created_at) >= cutoff)
    if score_type == "ai":
        base = base.filter(UserJobMatch.ai_score.is_not(None))
    elif score_type == "quick":
        base = base.filter(UserJobMatch.ai_score.is_(None))

    if sort == "date":
        order_cols = (
            func.coalesce(Job.posted_at, UserJobMatch.created_at).desc(),
            UserJobMatch.created_at.desc(),
        )
    else:
        order_cols = (
            func.coalesce(UserJobMatch.ai_score, UserJobMatch.quick_score).desc(),
            UserJobMatch.created_at.desc(),
        )

    total = base.count()
    rows = base.order_by(*order_cols).offset((page - 1) * page_size).limit(page_size).all()
    unread_count = (
        db.query(UserJobMatch)
        .filter(UserJobMatch.user_id == user.id, UserJobMatch.seen_at.is_(None))
        .count()
    )

    items = [_serialize_match(match, job, fact, include_description=False) for match, job, fact in rows]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "unread_count": unread_count,
        "next_run_eta": _compute_next_run_eta(),
    }


@router.get("/matches/{match_id}")
def get_match_detail(
    match_id: str,
    ref: Optional[str] = Query(default=None),
    nid: Optional[str] = Query(default=None),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Fetch a single match scoped to current_user.id, marking seen_at and digest click_at."""
    match_uuid = _parse_uuid_or_404(match_id, "Match not found")
    row = (
        db.query(UserJobMatch, Job, JobFact)
        .join(Job, Job.id == UserJobMatch.job_id)
        .outerjoin(JobFact, JobFact.job_id == Job.id)
        .filter(UserJobMatch.id == match_uuid, UserJobMatch.user_id == user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    match, job, fact = row
    now = _utcnow()
    dirty = False

    if match.seen_at is None:
        match.seen_at = now
        dirty = True

    if ref == "digest" and nid:
        try:
            nid_uuid = uuid.UUID(nid)
        except ValueError:
            nid_uuid = None
        if nid_uuid is not None:
            notif = (
                db.query(Notification)
                .filter(Notification.id == nid_uuid, Notification.user_id == user.id)
                .first()
            )
            if notif is not None and notif.clicked_at is None:
                notif.clicked_at = now
                dirty = True

    if dirty:
        db.commit()
        db.refresh(match)

    return _serialize_match(match, job, fact, include_description=True)


@router.patch("/matches/{match_id}/status")
def update_match_status(
    match_id: str,
    payload: MatchStatusUpdate,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Update Kanban status of a match owned by current_user.id."""
    match_uuid = _parse_uuid_or_404(match_id, "Match not found")
    match = (
        db.query(UserJobMatch)
        .filter(UserJobMatch.id == match_uuid, UserJobMatch.user_id == user.id)
        .first()
    )
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    match.status = payload.status
    if match.seen_at is None:
        match.seen_at = _utcnow()

    db.commit()
    db.refresh(match)
    return {
        "id": str(match.id),
        "status": match.status,
        "seen_at": match.seen_at.isoformat() if match.seen_at else None,
    }
