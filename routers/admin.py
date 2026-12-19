"""
routers/admin.py
----------------
Phase 6 role-gated Admin & Analytics API (`/api/admin/*`).
Every endpoint enforces `Depends(require_admin)`.
"""

from __future__ import annotations

import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from config.settings import settings
from db.database import get_db
from db.models import (
    AuditLog,
    Company,
    CompanySuggestion,
    InviteCode,
    LlmUsage,
    Notification,
    PipelineEvent,
    PipelineRun,
    Source,
    User,
    UserJobMatch,
    UserPreference,
)
from pipeline.quota import get_shared_tokens_used_today, get_user_reviews_used_today, ist_today
from pipeline.watchdog import evaluate_alerts
from scripts.import_companies import import_companies_csv
from sources.detector import detect_company_ats
from sources.registry import get_adapter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _audit(db: Session, actor_id: uuid.UUID, action: str, target: str, meta: Optional[Dict[str, Any]] = None) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=actor_id,
            action=action,
            target=target,
            meta=meta or {},
        )
    )


# --------------------------------------------------------------------------- #
# 1. Overview Analytics
# --------------------------------------------------------------------------- #


@router.get("/overview")
def admin_overview(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    now = _utcnow()
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)

    signups_total = db.query(User).count()
    active_users = db.query(User).filter(User.status == "active").count()
    dau = db.query(User).filter(User.last_seen_at >= day_ago).count()
    wau = db.query(User).filter(User.last_seen_at >= week_ago).count()
    onboarding_completed = db.query(User).filter(User.onboarding_step >= 8).count()

    matches_total = db.query(UserJobMatch).count()
    matches_viewed = db.query(UserJobMatch).filter(UserJobMatch.seen_at.is_not(None)).count()
    matches_saved = db.query(UserJobMatch).filter(UserJobMatch.status == "saved").count()
    matches_applied = db.query(UserJobMatch).filter(UserJobMatch.status == "applied").count()
    digest_clicks = db.query(Notification).filter(Notification.clicked_at.is_not(None)).count()

    total_runs = db.query(PipelineRun).count()
    failed_runs = db.query(PipelineRun).filter(PipelineRun.status == "failed").count()
    error_rate = round((failed_runs / float(total_runs)) * 100.0, 1) if total_runs > 0 else 0.0

    watchdog = evaluate_alerts(db, now=now)

    return {
        "signups_total": signups_total,
        "active_users": active_users,
        "dau": dau,
        "wau": wau,
        "onboarding_completed": onboarding_completed,
        "onboarding_completion_pct": round((onboarding_completed / float(signups_total)) * 100.0, 1)
        if signups_total > 0
        else 0.0,
        "matches_total": matches_total,
        "matches_viewed": matches_viewed,
        "matches_saved": matches_saved,
        "matches_applied": matches_applied,
        "digest_clicks": digest_clicks,
        "total_runs": total_runs,
        "failed_runs": failed_runs,
        "error_rate_pct": error_rate,
        "active_alerts": watchdog["alerts"],
    }


# --------------------------------------------------------------------------- #
# 2. Users Management (read-only preferences summary)
# --------------------------------------------------------------------------- #


class UserStatusPatchRequest(BaseModel):
    status: Literal["active", "paused", "banned"]


@router.get("/users")
def admin_list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    today = ist_today()
    users = db.query(User).order_by(User.created_at.desc()).all()
    items = []
    for u in users:
        items.append(
            {
                "id": str(u.id),
                "email": u.email,
                "name": u.name,
                "role": u.role,
                "status": u.status,
                "onboarding_step": int(u.onboarding_step or 0),
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "last_seen_at": u.last_seen_at.isoformat() if u.last_seen_at else None,
                "reviews_used_today": get_user_reviews_used_today(db, u.id, date_ist=today),
            }
        )
    return {"items": items, "total": len(items)}


@router.patch("/users/{user_id}/status")
def admin_update_user_status(
    user_id: uuid.UUID,
    payload: UserStatusPatchRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if target.id == admin.id and payload.status == "banned":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot ban yourself")

    prev = target.status
    target.status = payload.status
    _audit(db, admin.id, "admin.user_status", str(target.id), {"from": prev, "to": payload.status})
    db.commit()
    return {"id": str(target.id), "status": target.status}


@router.get("/users/{user_id}/preferences")
def admin_view_user_preferences(
    user_id: uuid.UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    pref = db.query(UserPreference).filter(UserPreference.user_id == user_id).first()
    if pref is None:
        return {"user_id": str(user_id), "preferences": None}
    return {
        "user_id": str(user_id),
        "preferences": {
            "job_types": list(pref.job_types or []),
            "target_roles": list(pref.target_roles or []),
            "fields": list(pref.fields or []),
            "locations": list(pref.locations or []),
            "remote_mode": pref.remote_mode,
            "enabled_sources": list(pref.enabled_sources or []),
            "digest_mode": pref.digest_mode,
        },
    }


# --------------------------------------------------------------------------- #
# 3. Invite Codes
# --------------------------------------------------------------------------- #


class CreateInviteRequest(BaseModel):
    code: Optional[str] = Field(default=None, max_length=64)
    max_uses: int = Field(default=1, ge=1, le=500)
    expires_in_days: Optional[int] = Field(default=14, ge=1, le=365)
    note: Optional[str] = Field(default=None, max_length=255)


@router.get("/invites")
def admin_list_invites(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    invites = db.query(InviteCode).order_by(InviteCode.created_at.desc()).all()
    items = []
    for inv in invites:
        used_by = [
            {"id": str(u.id), "email": u.email}
            for u in db.query(User).filter(User.invite_id == inv.id).all()
        ]
        items.append(
            {
                "id": str(inv.id),
                "code": inv.code,
                "max_uses": inv.max_uses,
                "used_count": inv.used_count,
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
                "revoked": bool(inv.revoked),
                "note": inv.note,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "used_by": used_by,
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/invites")
def admin_create_invite(
    payload: CreateInviteRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    code = (payload.code or f"BETA-{secrets.token_hex(4).upper()}").strip().upper()
    if db.query(InviteCode).filter(InviteCode.code == code).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invite code already exists")

    expires_at = (
        _utcnow() + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    inv = InviteCode(
        id=uuid.uuid4(),
        code=code,
        created_by=admin.id,
        max_uses=payload.max_uses,
        used_count=0,
        expires_at=expires_at,
        note=payload.note,
        revoked=False,
    )
    db.add(inv)
    _audit(db, admin.id, "admin.invite_create", code, {"max_uses": payload.max_uses})
    db.commit()
    return {
        "id": str(inv.id),
        "code": inv.code,
        "max_uses": inv.max_uses,
        "used_count": inv.used_count,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "revoked": False,
        "note": inv.note,
        "used_by": [],
    }


@router.post("/invites/{invite_id}/revoke")
def admin_revoke_invite(
    invite_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    inv = db.query(InviteCode).filter(InviteCode.id == invite_id).first()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    inv.revoked = True
    _audit(db, admin.id, "admin.invite_revoke", inv.code, {})
    db.commit()
    return {"id": str(inv.id), "revoked": True}


# --------------------------------------------------------------------------- #
# 4. Sources & Companies + Suggestions
# --------------------------------------------------------------------------- #


class SourcePatchRequest(BaseModel):
    globally_enabled: bool


class CsvImportRequest(BaseModel):
    csv_text: str = Field(..., min_length=1)
    run_detection: bool = False


class SuggestionReviewRequest(BaseModel):
    action: Literal["approve", "reject"]


@router.get("/sources")
def admin_list_sources(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sources = db.query(Source).filter(Source.key != "legacy_v2").order_by(Source.key.asc()).all()
    return {
        "items": [
            {
                "key": s.key,
                "display_name": s.display_name,
                "kind": s.kind,
                "globally_enabled": bool(s.globally_enabled),
                "status": s.status,
                "consecutive_failures": int(s.consecutive_failures or 0),
                "avg_yield": float(s.avg_yield or 0.0),
                "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
                "notes": s.notes,
            }
            for s in sources
        ]
    }


@router.patch("/sources/{source_key}")
def admin_toggle_source(
    source_key: str,
    payload: SourcePatchRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.key == source_key).first()
    if src is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    src.globally_enabled = payload.globally_enabled
    _audit(db, admin.id, "admin.source_toggle", source_key, {"globally_enabled": payload.globally_enabled})
    db.commit()
    return {"key": src.key, "globally_enabled": bool(src.globally_enabled)}


@router.post("/sources/{source_key}/probe")
def admin_probe_source(
    source_key: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.key == source_key).first()
    if src is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    adapter = get_adapter(source_key)
    ok = bool(adapter.health_probe()) if adapter else False
    if ok:
        src.status = "healthy"
        src.consecutive_failures = 0
        src.last_success_at = _utcnow()
        src.notes = None
    _audit(db, admin.id, "admin.source_probe", source_key, {"healthy": ok})
    db.commit()
    return {"key": src.key, "healthy": ok, "status": src.status}


@router.get("/companies")
def admin_list_companies(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(Company)
    if status_filter:
        q = q.filter(Company.status == status_filter)
    total = q.count()
    rows = q.order_by(Company.created_at.desc()).limit(limit).all()
    return {
        "total": total,
        "items": [
            {
                "id": str(c.id),
                "name": c.name,
                "domain": c.domain,
                "careers_url": c.careers_url,
                "ats_type": c.ats_type,
                "ats_slug": c.ats_slug,
                "status": c.status,
                "consecutive_failures": int(c.consecutive_failures or 0),
                "last_job_count": int(c.last_job_count or 0),
                "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
            }
            for c in rows
        ],
    }


@router.post("/companies/import")
def admin_import_companies(
    payload: CsvImportRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stats = import_companies_csv(db, payload.csv_text, run_detection=payload.run_detection)
    _audit(db, admin.id, "admin.companies_import", "csv", stats)
    db.commit()
    return stats


@router.post("/companies/{company_id}/redetect")
def admin_redetect_company(
    company_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    comp = db.query(Company).filter(Company.id == company_id).first()
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    target = comp.careers_url or comp.domain or comp.name
    det = detect_company_ats(target, company_name=comp.name)
    comp.ats_type = det.ats_type
    comp.ats_slug = det.ats_slug
    comp.status = det.status
    comp.last_job_count = det.job_count
    if det.status == "verified":
        comp.consecutive_failures = 0
    _audit(db, admin.id, "admin.company_redetect", str(comp.id), {"status": comp.status, "ats_type": comp.ats_type})
    db.commit()
    return {"id": str(comp.id), "status": comp.status, "ats_type": comp.ats_type, "ats_slug": comp.ats_slug}


@router.get("/suggestions")
def admin_list_suggestions(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(CompanySuggestion).order_by(CompanySuggestion.created_at.desc()).limit(100).all()
    return {
        "items": [
            {
                "id": str(s.id),
                "user_id": str(s.user_id),
                "name_or_url": s.name_or_url,
                "status": s.status,
                "detected_company_id": str(s.detected_company_id) if s.detected_company_id else None,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in rows
        ]
    }


@router.post("/suggestions/{suggestion_id}/review")
def admin_review_suggestion(
    suggestion_id: uuid.UUID,
    payload: SuggestionReviewRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sug = db.query(CompanySuggestion).filter(CompanySuggestion.id == suggestion_id).first()
    if sug is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")

    if payload.action == "approve":
        det = detect_company_ats(sug.name_or_url)
        comp = Company(
            id=uuid.uuid4(),
            name=(det.name or sug.name_or_url)[:255],
            domain=det.domain,
            careers_url=det.careers_url,
            ats_type=det.ats_type,
            ats_slug=det.ats_slug,
            status=det.status,
            added_by="user",
            tags=[],
            last_job_count=det.job_count,
        )
        db.add(comp)
        db.flush()
        sug.status = "approved"
        sug.detected_company_id = comp.id
    else:
        sug.status = "rejected"

    sug.reviewed_by = admin.id
    _audit(db, admin.id, f"admin.suggestion_{payload.action}", str(sug.id), {"name_or_url": sug.name_or_url})
    db.commit()
    return {"id": str(sug.id), "status": sug.status}


# --------------------------------------------------------------------------- #
# 5. Pipeline Runs, Live Events & Dispatch Trigger
# --------------------------------------------------------------------------- #


@router.get("/runs")
def admin_list_runs(
    limit: int = Query(default=30, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    runs = db.query(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(limit).all()
    now = _utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_runs = db.query(PipelineRun).filter(PipelineRun.started_at >= month_start).all()
    gh_minutes = 0.0
    for r in month_runs:
        if r.started_at and r.finished_at:
            gh_minutes += max(0.0, (r.finished_at - r.started_at).total_seconds() / 60.0)

    return {
        "gh_minutes_this_month": round(gh_minutes, 1),
        "items": [
            {
                "id": str(r.id),
                "trigger": r.trigger,
                "status": r.status,
                "stage": r.stage,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "stats": r.stats or {},
                "gh_run_url": r.gh_run_url,
            }
            for r in runs
        ],
    }


@router.get("/runs/{run_id}/events")
def admin_run_events(
    run_id: uuid.UUID,
    request: Request,
    stream: bool = Query(default=False),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    run = db.query(PipelineRun).filter(PipelineRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline run not found")

    events = (
        db.query(PipelineEvent)
        .filter(PipelineEvent.run_id == run_id)
        .order_by(PipelineEvent.ts.asc())
        .limit(500)
        .all()
    )
    serialized = [
        {
            "id": str(e.id),
            "ts": e.ts.isoformat() if e.ts else None,
            "level": e.level,
            "stage": e.stage,
            "message": e.message,
            "platform": e.platform,
        }
        for e in events
    ]
    accept = request.headers.get("accept", "")
    if stream or "text/event-stream" in accept:
        def _gen():
            for ev in serialized:
                yield f"data: {json.dumps(ev)}\n\n"
        return StreamingResponse(_gen(), media_type="text/event-stream")

    return {"run_id": str(run_id), "items": serialized}


@router.post("/runs/trigger")
def admin_trigger_run(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    token = (settings.github_dispatch_token or "").strip()
    repo = (settings.github_repo or "").strip()
    if not token or not repo:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GITHUB_DISPATCH_TOKEN or GITHUB_REPO is not configured.",
        )

    url = f"https://api.github.com/repos/{repo}/actions/workflows/cron_pipeline.yml/dispatches"
    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            json={"ref": "main"},
            timeout=10.0,
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    if resp.status_code not in (200, 201, 204):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub Actions dispatch returned HTTP {resp.status_code}",
        )

    _audit(db, admin.id, "admin.pipeline_trigger", repo, {})
    db.commit()
    return {"triggered": True, "repo": repo}


# --------------------------------------------------------------------------- #
# 6. LLM Usage, Infra Health & Audit Log
# --------------------------------------------------------------------------- #


@router.get("/llm-usage")
def admin_llm_usage(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    today = ist_today()
    daily_limit = int(settings.groq_daily_token_limit or 200_000)
    shared_used = get_shared_tokens_used_today(db, date_ist=today)

    by_model_rows = (
        db.query(
            LlmUsage.model,
            LlmUsage.key_source,
            func.coalesce(func.sum(LlmUsage.calls), 0),
            func.coalesce(func.sum(LlmUsage.tokens_in + LlmUsage.tokens_out), 0),
        )
        .filter(LlmUsage.date == today)
        .group_by(LlmUsage.model, LlmUsage.key_source)
        .all()
    )
    by_model = [
        {
            "model": m,
            "key_source": ks,
            "calls": int(c or 0),
            "tokens": int(t or 0),
        }
        for m, ks, c, t in by_model_rows
    ]

    return {
        "date_ist": str(today),
        "shared_tokens_used_today": shared_used,
        "shared_token_limit": daily_limit,
        "shared_budget_remaining": max(0, daily_limit - shared_used),
        "shared_budget_pct": round((shared_used / float(daily_limit)) * 100.0, 1) if daily_limit > 0 else 0.0,
        "by_model": by_model,
    }


@router.get("/infra")
def admin_infra_health(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    watchdog = evaluate_alerts(db)
    email_sent = db.query(Notification).filter(Notification.channel == "email", Notification.status == "sent").count()
    email_failed = db.query(Notification).filter(Notification.channel == "email", Notification.status == "failed").count()
    return {
        **watchdog["metrics"],
        "alerts": watchdog["alerts"],
        "emails_sent_total": email_sent,
        "emails_failed_total": email_failed,
    }


@router.get("/audit")
def admin_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(AuditLog).order_by(AuditLog.ts.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": str(a.id),
                "actor_id": str(a.actor_id) if a.actor_id else None,
                "action": a.action,
                "target": a.target,
                "ts": a.ts.isoformat() if a.ts else None,
                "meta": a.meta or {},
            }
            for a in rows
        ]
    }
