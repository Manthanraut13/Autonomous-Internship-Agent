"""
Tiers 1-4 backend API user-flow tests for Phase 3 (Onboarding Wizard & User Dashboard).

Covers Features F1 and F3-F12 across:
  - Auth & status gating (401 unauthenticated, 403 pending/banned, paused allowed)
  - Onboarding step persistence & completion (routers/profile.py)
  - Profile GET/PUT, digest recomputation & embedding invalidation
  - Preferences, Sources (excluding legacy_v2), Companies & Watchlist
  - Matches inbox (pagination, filters, sorting, unread_count, next_run_eta)
  - Match detail, seen_at & ?ref=digest&nid= click tracking, 7-status tracker
  - Notifications (newest-first, unread_only, read, read-all, cross-user isolation)
  - Account pause/resume, JSON data export (never exposes encrypted_key), account delete
    (anonymizing LlmUsage, deleting user rows, Supabase Admin DELETE via httpx/respx)
  - Tier 4 end-to-end invited student lifecycle
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
import jwt
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
from db.database import get_db
from db.models import (
    AuditLog,
    Base,
    Company,
    CompanySuggestion,
    InviteCode,
    Job,
    JobFact,
    LlmUsage,
    Notification,
    Source,
    User,
    UserApiKey,
    UserJobMatch,
    UserPreference,
    UserProfile,
)
from main import app
from routers import auth_invites

JWT_SECRET = "test-phase3-e2e-jwt-secret-at-least-32-chars-long"
SUPABASE_URL = "https://example.supabase.co"
SUPABASE_SERVICE_ROLE = "test-service-role-secret-key-12345"

SEEDED_SOURCES: List[Tuple[str, str, str, bool, str]] = [
    ("ats_greenhouse", "Greenhouse ATS", "ats_api", True, "healthy"),
    ("ats_lever", "Lever ATS", "ats_api", True, "healthy"),
    ("ats_ashby", "Ashby ATS", "ats_api", True, "healthy"),
    ("ats_smartrecruiters", "SmartRecruiters ATS", "ats_api", True, "healthy"),
    ("ats_recruitee", "Recruitee ATS", "ats_api", True, "healthy"),
    ("jsonld_careers", "Company Career Pages (JSON-LD)", "jsonld", True, "healthy"),
    ("adzuna", "Adzuna Jobs API", "aggregator_api", True, "healthy"),
    ("remotive", "Remotive", "aggregator_api", True, "healthy"),
    ("himalayas", "Himalayas", "aggregator_api", True, "healthy"),
    ("curated_feeds", "Curated Community Feeds", "feed", True, "healthy"),
    ("legacy_v2", "Legacy v2 Archive", "feed", False, "down"),
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_token(
    uid: uuid.UUID,
    email: str,
    *,
    name: str = "Test User",
    email_verified: bool = True,
    aud: str = "authenticated",
    exp_offset: int = 3600,
    secret: str = JWT_SECRET,
) -> str:
    return jwt.encode(
        {
            "sub": str(uid),
            "email": email,
            "email_verified": email_verified,
            "aud": aud,
            "exp": int(time.time()) + exp_offset,
            "user_metadata": {"full_name": name},
        },
        secret,
        algorithm="HS256",
    )


def auth_headers(uid: uuid.UUID, email: str, **kwargs: Any) -> Dict[str, str]:
    return {"Authorization": f"Bearer {make_token(uid, email, **kwargs)}"}


@pytest.fixture()
def api_env(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "testing", True)
    monkeypatch.setattr(settings, "supabase_url", SUPABASE_URL)
    monkeypatch.setattr(settings, "supabase_service_role_key", SUPABASE_SERVICE_ROLE)

    auth_invites._invite_ip_limiter._failures.clear()
    auth_invites._invite_user_limiter._failures.clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    with TestingSession() as db:
        for key, display_name, kind, enabled, st in SEEDED_SOURCES:
            db.add(
                Source(
                    key=key,
                    display_name=display_name,
                    kind=kind,
                    globally_enabled=enabled,
                    status=st,
                    avg_yield=12.5 if enabled else 0.0,
                )
            )
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        # Instantiate TestClient(app) WITHOUT `with` so lifespan/init_db() does not hit .env Postgres
        yield TestClient(app), TestingSession
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def seed_user(
    SessionLocal,
    *,
    status: str = "active",
    role: str = "user",
    onboarding_step: int = 0,
    email: Optional[str] = None,
    name: str = "Test User",
) -> Tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    em = email or f"user-{uid.hex[:8]}@example.com"
    with SessionLocal() as db:
        db.add(
            User(
                id=uid,
                email=em,
                name=name,
                role=role,
                status=status,
                onboarding_step=onboarding_step,
            )
        )
        db.commit()
    return uid, em


def seed_company(
    SessionLocal,
    *,
    name: str = "Acme Corp",
    domain: str = "acme.example.com",
    ats_type: str = "greenhouse",
    status: str = "verified",
    last_job_count: int = 5,
) -> Company:
    comp = Company(
        id=uuid.uuid4(),
        name=name,
        domain=domain,
        careers_url=f"https://{domain}/careers",
        ats_type=ats_type,
        ats_slug=name.lower().replace(" ", "-"),
        status=status,
        added_by="admin",
        tags=["tech", "remote"],
        last_job_count=last_job_count,
    )
    with SessionLocal() as db:
        db.add(comp)
        db.commit()
        db.refresh(comp)
    return comp


def seed_job_and_match(
    SessionLocal,
    *,
    user_id: uuid.UUID,
    source_key: str = "remotive",
    company_obj: Optional[Company] = None,
    title: str = "Software Engineering Intern",
    company_name: str = "Acme Corp",
    location: str = "Remote",
    remote_flag: bool = True,
    job_type: str = "internship",
    description: str = "Work on Python, FastAPI, and PostgreSQL backend services.",
    quick_score: float = 82.0,
    ai_score: Optional[float] = None,
    ai_reasoning: Optional[str] = None,
    key_matches: Optional[List[str]] = None,
    status: str = "new",
    seen_at: Optional[datetime] = None,
    notified_at: Optional[datetime] = None,
    created_at: Optional[datetime] = None,
    required_skills: Optional[List[str]] = None,
) -> Tuple[Job, UserJobMatch]:
    ts = created_at or _utcnow()
    job_id = uuid.uuid4()
    job = Job(
        id=job_id,
        dedupe_key=f"dedupe-{job_id.hex}",
        canonical_url=f"https://jobs.example.com/{job_id.hex}",
        apply_url=f"https://jobs.example.com/{job_id.hex}/apply",
        title=title,
        company=company_obj.name if company_obj else company_name,
        company_id=company_obj.id if company_obj else None,
        location=location,
        remote_flag=remote_flag,
        job_type=job_type,
        description=description,
        posted_at=ts,
        first_seen_at=ts,
        last_seen_at=ts,
        source_key=source_key,
        sources=[source_key],
    )
    fact = JobFact(
        job_id=job_id,
        required_skills=required_skills if required_skills is not None else ["Python", "FastAPI"],
        seniority="intern",
        domain="Software Engineering",
        summary=f"Summary for {title}",
        extracted_by="rules",
    )
    match = UserJobMatch(
        id=uuid.uuid4(),
        user_id=user_id,
        job_id=job_id,
        quick_score=quick_score,
        ai_score=ai_score,
        ai_reasoning=ai_reasoning,
        key_matches=key_matches if key_matches is not None else ["Python", "FastAPI"],
        status=status,
        seen_at=seen_at,
        notified_at=notified_at,
        created_at=ts,
    )
    with SessionLocal() as db:
        db.add(job)
        db.add(fact)
        db.add(match)
        db.commit()
        db.refresh(job)
        db.refresh(match)
    return job, match


def seed_notification(
    SessionLocal,
    *,
    user_id: uuid.UUID,
    notif_type: str = "digest",
    channel: str = "in_app",
    payload: Optional[Dict[str, Any]] = None,
    read_at: Optional[datetime] = None,
    clicked_at: Optional[datetime] = None,
    sent_at: Optional[datetime] = None,
) -> Notification:
    notif = Notification(
        id=uuid.uuid4(),
        user_id=user_id,
        type=notif_type,
        channel=channel,
        payload=payload if payload is not None else {"title": "New matches ready", "count": 2},
        idempotency_key=f"notif-{uuid.uuid4()}",
        sent_at=sent_at or _utcnow(),
        read_at=read_at,
        clicked_at=clicked_at,
        status="sent",
    )
    with SessionLocal() as db:
        db.add(notif)
        db.commit()
        db.refresh(notif)
    return notif


# =========================================================================== #
# 1. Auth & Status Gating across Phase 3 User Endpoints                       #
# =========================================================================== #


def test_unauthenticated_requests_return_401(api_env):
    client, _ = api_env
    dummy_id = str(uuid.uuid4())
    endpoints = [
        ("PATCH", "/api/me/onboarding-step", {"onboarding_step": 1}),
        ("GET", "/api/profile", None),
        ("PUT", "/api/profile", {"headline": "Intern"}),
        ("POST", "/api/onboarding/complete", {"accept_privacy": True}),
        ("GET", "/api/preferences", None),
        ("PUT", "/api/preferences", {"digest_mode": "both"}),
        ("GET", "/api/sources", None),
        ("PUT", "/api/preferences/sources", {"enabled_sources": ["remotive"]}),
        ("GET", "/api/companies", None),
        ("PUT", "/api/watchlist", {"watchlist_company_ids": []}),
        ("GET", "/api/matches", None),
        ("GET", f"/api/matches/{dummy_id}", None),
        ("PATCH", f"/api/matches/{dummy_id}/status", {"status": "saved"}),
        ("GET", "/api/notifications", None),
        ("PATCH", f"/api/notifications/{dummy_id}/read", None),
        ("POST", "/api/notifications/read-all", None),
        ("POST", "/api/account/pause", {"paused": True}),
        ("GET", "/api/account/export", None),
        ("DELETE", "/api/account", None),
    ]
    for method, path, body in endpoints:
        res = client.request(method, path, json=body)
        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"


def test_pending_and_banned_users_blocked_with_403_codes(api_env):
    client, SessionLocal = api_env
    pending_uid, pending_email = seed_user(SessionLocal, status="pending")
    banned_uid, banned_email = seed_user(SessionLocal, status="banned")

    protected = [
        ("GET", "/api/profile", None),
        ("PATCH", "/api/me/onboarding-step", {"onboarding_step": 2}),
        ("GET", "/api/preferences", None),
        ("GET", "/api/sources", None),
        ("GET", "/api/companies", None),
        ("GET", "/api/matches", None),
        ("GET", "/api/notifications", None),
        ("GET", "/api/account/export", None),
    ]
    for method, path, body in protected:
        rp = client.request(method, path, json=body, headers=auth_headers(pending_uid, pending_email))
        assert rp.status_code == 403, f"Pending user on {method} {path} returned {rp.status_code}"
        assert rp.json()["detail"]["code"] == "invite_required"

        rb = client.request(method, path, json=body, headers=auth_headers(banned_uid, banned_email))
        assert rb.status_code == 403, f"Banned user on {method} {path} returned {rb.status_code}"
        assert rb.json()["detail"]["code"] == "account_banned"


def test_paused_user_allowed_on_user_endpoints(api_env):
    client, SessionLocal = api_env
    paused_uid, paused_email = seed_user(SessionLocal, status="paused", onboarding_step=8)
    hdrs = auth_headers(paused_uid, paused_email)

    assert client.get("/api/profile", headers=hdrs).status_code == 200
    assert client.get("/api/matches", headers=hdrs).status_code == 200
    assert client.get("/api/account/export", headers=hdrs).status_code == 200

    res_resume = client.post("/api/account/pause", json={"paused": False}, headers=hdrs)
    assert res_resume.status_code == 200
    assert res_resume.json()["status"] == "active"


# =========================================================================== #
# 2. Onboarding Step, Profile & Completion (F1, F3, F4)                       #
# =========================================================================== #


def test_onboarding_step_boundaries_and_validation(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active", onboarding_step=0)
    hdrs = auth_headers(uid, email)

    for step in (0, 1, 4, 8):
        res = client.patch("/api/me/onboarding-step", json={"onboarding_step": step}, headers=hdrs)
        assert res.status_code == 200
        assert res.json()["onboarding_step"] == step
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == uid).one()
            assert user.onboarding_step == step

    for bad_step in (-1, 9, 99):
        res_bad = client.patch("/api/me/onboarding-step", json={"onboarding_step": bad_step}, headers=hdrs)
        assert res_bad.status_code == 422


def test_get_profile_safe_defaults_and_put_profile_updates_digest_and_resets_embedding(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active")
    hdrs = auth_headers(uid, email)

    r_default = client.get("/api/profile", headers=hdrs)
    assert r_default.status_code == 200
    default_data = r_default.json()
    assert default_data["user_id"] == str(uid)
    assert default_data["headline"] is None
    assert default_data["skills"] == []
    assert default_data["education"] == []
    assert default_data["experience"] == []
    assert default_data["experience_level"] == "intern"
    assert default_data["has_resume"] is False
    assert default_data["resume_hash"] is None

    # Pre-seed an embedding to ensure PUT /api/profile invalidates it on change
    with SessionLocal() as db:
        db.add(
            UserProfile(
                user_id=uid,
                headline="Old Headline",
                skills=["HTML"],
                education=[],
                experience=[],
                experience_level="intern",
                profile_digest="Level: intern\nHeadline: Old Headline",
                profile_embedding=[0.12] * 384,
            )
        )
        db.commit()

    payload = {
        "headline": "Backend & Data Intern",
        "skills": ["Python", "FastAPI", "PostgreSQL"],
        "education": [{"summary": "B.Tech Computer Science 2027"}],
        "experience": [{"summary": "Software Intern at StartupX"}],
        "experience_level": "entry",
    }
    r_put = client.put("/api/profile", json=payload, headers=hdrs)
    assert r_put.status_code == 200
    updated = r_put.json()
    assert updated["headline"] == "Backend & Data Intern"
    assert updated["skills"] == ["Python", "FastAPI", "PostgreSQL"]
    assert updated["experience_level"] == "entry"
    assert updated["profile_digest"]
    assert "Backend & Data Intern" in updated["profile_digest"]
    assert "Python" in updated["profile_digest"]

    with SessionLocal() as db:
        prof = db.query(UserProfile).filter(UserProfile.user_id == uid).one()
        assert prof.profile_embedding is None
        assert prof.profile_digest == updated["profile_digest"]

    # Validate all allowed experience_level values and reject invalid
    for valid_lvl in ("intern", "entry", "mid", "senior"):
        r_lvl = client.put("/api/profile", json={"experience_level": valid_lvl}, headers=hdrs)
        assert r_lvl.status_code == 200
        assert r_lvl.json()["experience_level"] == valid_lvl

    r_bad_lvl = client.put("/api/profile", json={"experience_level": "executive"}, headers=hdrs)
    assert r_bad_lvl.status_code == 422


def test_onboarding_complete_rejects_declined_privacy_and_creates_default_rows(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active", onboarding_step=2)
    hdrs = auth_headers(uid, email)

    r_reject = client.post("/api/onboarding/complete", json={"accept_privacy": False}, headers=hdrs)
    assert r_reject.status_code == 400

    r_reject_none = client.post("/api/onboarding/complete", json={"accept_privacy": None}, headers=hdrs)
    assert r_reject_none.status_code == 400

    # User skipped profile & preference steps; complete must ensure both rows exist
    r_ok = client.post("/api/onboarding/complete", json={"accept_privacy": True}, headers=hdrs)
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["onboarding_step"] == 8
    assert body["privacy_accepted_at"] is not None

    with SessionLocal() as db:
        user = db.query(User).filter(User.id == uid).one()
        assert user.onboarding_step == 8
        assert user.privacy_accepted_at is not None
        assert db.query(UserProfile).filter(UserProfile.user_id == uid).first() is not None
        assert db.query(UserPreference).filter(UserPreference.user_id == uid).first() is not None
        audit = (
            db.query(AuditLog)
            .filter(AuditLog.actor_id == uid, AuditLog.action == "onboarding.complete")
            .first()
        )
        assert audit is not None

    # Empty JSON object {} and omitted body default accept_privacy to True and complete onboarding
    uid_empty, email_empty = seed_user(SessionLocal, status="active", onboarding_step=3)
    r_empty = client.post("/api/onboarding/complete", json={}, headers=auth_headers(uid_empty, email_empty))
    assert r_empty.status_code == 200
    assert r_empty.json()["onboarding_step"] == 8
    assert r_empty.json()["privacy_accepted_at"] is not None

    uid_omitted, email_omitted = seed_user(SessionLocal, status="active", onboarding_step=4)
    r_omitted = client.post("/api/onboarding/complete", headers=auth_headers(uid_omitted, email_omitted))
    assert r_omitted.status_code == 200
    assert r_omitted.json()["onboarding_step"] == 8
    assert r_omitted.json()["privacy_accepted_at"] is not None


# =========================================================================== #
# 3. Preferences, Sources & Watchlist (F5, F6, F7)                            #
# =========================================================================== #


def test_preferences_defaults_full_partial_updates_and_validation(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active")
    hdrs = auth_headers(uid, email)

    r_def = client.get("/api/preferences", headers=hdrs)
    assert r_def.status_code == 200
    defaults = r_def.json()
    assert defaults["remote_mode"] == "any"
    assert defaults["max_age_days"] == 7
    assert defaults["min_quick_score"] == 40.0
    assert defaults["digest_mode"] == "both"
    assert defaults["job_types"] == []

    full_payload = {
        "job_types": ["internship", "full_time"],
        "target_roles": ["Backend Intern", "Data Analyst Intern"],
        "fields": ["Software Engineering", "Data"],
        "include_keywords": ["Python", "SQL"],
        "exclude_keywords": ["Senior", "Director"],
        "exclude_companies": ["SpamCorp"],
        "locations": ["Bengaluru", "Remote"],
        "remote_mode": "hybrid",
        "min_stipend": 25000,
        "max_age_days": 14,
        "min_quick_score": 55.0,
        "enabled_sources": ["remotive", "ats_greenhouse"],
        "watchlist_company_ids": [],
        "muted_company_ids": [],
        "digest_mode": "morning",
    }
    r_full = client.put("/api/preferences", json=full_payload, headers=hdrs)
    assert r_full.status_code == 200
    assert r_full.json()["remote_mode"] == "hybrid"
    assert r_full.json()["min_stipend"] == 25000
    assert r_full.json()["digest_mode"] == "morning"

    # Partial update on boundary values
    r_partial = client.put(
        "/api/preferences",
        json={"digest_mode": "evening", "min_stipend": 0, "max_age_days": 1, "min_quick_score": 100.0},
        headers=hdrs,
    )
    assert r_partial.status_code == 200
    assert r_partial.json()["digest_mode"] == "evening"
    assert r_partial.json()["min_stipend"] == 0
    assert r_partial.json()["max_age_days"] == 1
    assert r_partial.json()["min_quick_score"] == 100.0

    r_zero_score = client.put("/api/preferences", json={"min_quick_score": 0.0}, headers=hdrs)
    assert r_zero_score.status_code == 200

    invalid_cases = [
        {"digest_mode": "weekly"},
        {"remote_mode": "telepathic"},
        {"min_stipend": -1},
        {"max_age_days": 0},
        {"max_age_days": -5},
        {"min_quick_score": -0.5},
        {"min_quick_score": 100.5},
        {"watchlist_company_ids": ["not-a-uuid"]},
        {"muted_company_ids": ["bad-uuid-123"]},
    ]
    for bad in invalid_cases:
        r_bad = client.put("/api/preferences", json=bad, headers=hdrs)
        assert r_bad.status_code == 422, f"Expected 422 for {bad}, got {r_bad.status_code}"

    for bad_sources in (
        {"enabled_sources": ["legacy_v2"]},
        {"enabled_sources": ["unknown_source"]},
        {"enabled_sources": ["remotive", "legacy_v2"]},
    ):
        r_bad_src = client.put("/api/preferences", json=bad_sources, headers=hdrs)
        assert r_bad_src.status_code in (400, 422), (
            f"Expected 400/422 for {bad_sources}, got {r_bad_src.status_code}"
        )


def test_sources_excludes_legacy_v2_and_validates_selection(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active")
    hdrs = auth_headers(uid, email)

    seed_company(SessionLocal, name="Stripe", ats_type="greenhouse", status="verified")
    seed_company(SessionLocal, name="Figma", ats_type="greenhouse", status="verified")

    r_src = client.get("/api/sources", headers=hdrs)
    assert r_src.status_code == 200
    data = r_src.json()
    keys = [s["key"] for s in data["sources"]]
    assert "legacy_v2" not in keys
    assert "remotive" in keys
    assert "ats_greenhouse" in keys

    gh = next(s for s in data["sources"] if s["key"] == "ats_greenhouse")
    assert gh["company_count"] >= 2
    assert gh["status"] == "healthy"
    assert "avg_yield" in gh

    r_ok = client.put(
        "/api/preferences/sources",
        json={"enabled_sources": ["remotive", "ats_greenhouse"]},
        headers=hdrs,
    )
    assert r_ok.status_code == 200
    assert set(r_ok.json()["enabled_sources"]) == {"remotive", "ats_greenhouse"}

    r_legacy = client.put(
        "/api/preferences/sources",
        json={"enabled_sources": ["legacy_v2"]},
        headers=hdrs,
    )
    assert r_legacy.status_code in (400, 422)

    r_unknown = client.put(
        "/api/preferences/sources",
        json={"enabled_sources": ["does_not_exist"]},
        headers=hdrs,
    )
    assert r_unknown.status_code in (400, 422)


def test_companies_search_filter_pagination_and_watchlist(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active")
    hdrs = auth_headers(uid, email)

    c1 = seed_company(SessionLocal, name="Linear Labs", domain="linear.app", ats_type="ashby", status="verified")
    c2 = seed_company(SessionLocal, name="Vercel Inc", domain="vercel.com", ats_type="greenhouse", status="verified")
    c3 = seed_company(SessionLocal, name="Broken Co", domain="broken.example", ats_type="lever", status="broken")
    c4 = seed_company(SessionLocal, name="Linearity Design", domain="linearity.io", ats_type="greenhouse", status="verified")

    r_wl = client.put(
        "/api/watchlist",
        json={
            "watchlist_company_ids": [str(c1.id), str(c2.id)],
            "muted_company_ids": [str(c3.id)],
        },
        headers=hdrs,
    )
    assert r_wl.status_code == 200
    assert set(r_wl.json()["watchlist_company_ids"]) == {str(c1.id), str(c2.id)}
    assert r_wl.json()["muted_company_ids"] == [str(c3.id)]

    r_bad_uuid = client.put(
        "/api/watchlist",
        json={"watchlist_company_ids": ["not-a-valid-uuid"]},
        headers=hdrs,
    )
    assert r_bad_uuid.status_code == 422

    # Search by query
    r_q = client.get("/api/companies", params={"q": "Linear"}, headers=hdrs)
    assert r_q.status_code == 200
    q_data = r_q.json()
    assert q_data["total"] == 2
    assert {item["id"] for item in q_data["items"]} == {str(c1.id), str(c4.id)}
    assert set(q_data["watchlist_company_ids"]) == {str(c1.id), str(c2.id)}
    assert q_data["muted_company_ids"] == [str(c3.id)]

    # Filter by status + ats_type
    r_filt = client.get(
        "/api/companies",
        params={"status": "verified", "ats_type": "greenhouse"},
        headers=hdrs,
    )
    assert r_filt.status_code == 200
    assert r_filt.json()["total"] == 2
    assert {item["id"] for item in r_filt.json()["items"]} == {str(c2.id), str(c4.id)}

    # Pagination
    r_page = client.get("/api/companies", params={"limit": 2, "offset": 1}, headers=hdrs)
    assert r_page.status_code == 200
    assert r_page.json()["total"] == 4
    assert len(r_page.json()["items"]) == 2


# =========================================================================== #
# 4. Matches, Digest Click Tracking & Kanban Status (F8, F9, F10)             #
# =========================================================================== #


def test_matches_pagination_filters_sorting_unread_and_isolation(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, _ = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)

    now = _utcnow()
    _, m1 = seed_job_and_match(
        SessionLocal,
        user_id=uid_a,
        source_key="ats_greenhouse",
        title="PyTorch ML Intern",
        company_name="OpenLab",
        quick_score=70.0,
        ai_score=94.0,
        ai_reasoning="Strong PyTorch match",
        status="new",
        seen_at=None,
        created_at=now - timedelta(hours=2),
    )
    _, m2 = seed_job_and_match(
        SessionLocal,
        user_id=uid_a,
        source_key="remotive",
        title="Frontend React Intern",
        company_name="WebCraft",
        quick_score=88.0,
        ai_score=None,
        status="saved",
        seen_at=now - timedelta(hours=1),
        created_at=now - timedelta(days=1),
    )
    _, m3 = seed_job_and_match(
        SessionLocal,
        user_id=uid_a,
        source_key="ats_greenhouse",
        title="Data Engineering Intern",
        company_name="DataFlow",
        quick_score=65.0,
        ai_score=78.0,
        status="new",
        seen_at=None,
        created_at=now - timedelta(days=10),
    )
    # User B's match must NEVER leak to User A
    _, m_b = seed_job_and_match(
        SessionLocal,
        user_id=uid_b,
        source_key="remotive",
        title="Secret User B Role",
        quick_score=99.0,
        ai_score=99.0,
        status="new",
    )

    r_all = client.get("/api/matches", headers=hdrs_a)
    assert r_all.status_code == 200
    d_all = r_all.json()
    assert d_all["total"] == 3
    assert d_all["unread_count"] == 2  # m1 and m3 have seen_at=None
    assert isinstance(d_all["next_run_eta"], str) and len(d_all["next_run_eta"]) > 0
    returned_ids = {item["id"] for item in d_all["items"]}
    assert returned_ids == {str(m1.id), str(m2.id), str(m3.id)}
    assert str(m_b.id) not in returned_ids

    # Pagination
    r_p1 = client.get("/api/matches", params={"page": 1, "page_size": 2, "sort": "date"}, headers=hdrs_a)
    assert r_p1.status_code == 200
    assert len(r_p1.json()["items"]) == 2
    assert r_p1.json()["items"][0]["id"] == str(m1.id)
    r_p2 = client.get("/api/matches", params={"page": 2, "page_size": 2, "sort": "date"}, headers=hdrs_a)
    assert len(r_p2.json()["items"]) == 1
    assert r_p2.json()["items"][0]["id"] == str(m3.id)

    # Filters: status, source, q, days, score_type, min_score
    r_status = client.get("/api/matches", params={"status": "saved"}, headers=hdrs_a)
    assert [i["id"] for i in r_status.json()["items"]] == [str(m2.id)]

    r_src_days = client.get(
        "/api/matches",
        params={"source": "ats_greenhouse", "days": 3},
        headers=hdrs_a,
    )
    assert [i["id"] for i in r_src_days.json()["items"]] == [str(m1.id)]

    r_q = client.get("/api/matches", params={"q": "PyTorch"}, headers=hdrs_a)
    assert [i["id"] for i in r_q.json()["items"]] == [str(m1.id)]

    r_ai = client.get(
        "/api/matches",
        params={"score_type": "ai", "min_score": 90, "sort": "score"},
        headers=hdrs_a,
    )
    assert [i["id"] for i in r_ai.json()["items"]] == [str(m1.id)]

    r_quick_sort = client.get("/api/matches", params={"score_type": "quick", "sort": "score"}, headers=hdrs_a)
    assert r_quick_sort.json()["items"][0]["id"] == str(m2.id)


def test_match_detail_sets_seen_at_and_digest_click_tracking(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, _ = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)

    job_a, match_a = seed_job_and_match(
        SessionLocal,
        user_id=uid_a,
        title="Platform Engineering Intern",
        required_skills=["Python", "Docker", "SQL"],
        seen_at=None,
    )
    _, match_b = seed_job_and_match(SessionLocal, user_id=uid_b, title="Other User Match")

    notif_a = seed_notification(SessionLocal, user_id=uid_a, notif_type="email_digest", channel="email")
    notif_b = seed_notification(SessionLocal, user_id=uid_b, notif_type="email_digest", channel="email")

    # Valid own digest click tracking
    r_detail = client.get(
        f"/api/matches/{match_a.id}",
        params={"ref": "digest", "nid": str(notif_a.id)},
        headers=hdrs_a,
    )
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["id"] == str(match_a.id)
    assert detail["job"]["id"] == str(job_a.id)
    assert detail["job"]["title"] == "Platform Engineering Intern"
    assert detail["job_facts"]["required_skills"] == ["Python", "Docker", "SQL"]

    with SessionLocal() as db:
        m_db = db.query(UserJobMatch).filter(UserJobMatch.id == match_a.id).one()
        n_db = db.query(Notification).filter(Notification.id == notif_a.id).one()
        assert m_db.seen_at is not None
        assert n_db.clicked_at is not None

    # Invalid nid or cross-user nid must NOT fail detail load and must NOT touch User B's notification
    r_bad_nid = client.get(
        f"/api/matches/{match_a.id}",
        params={"ref": "digest", "nid": "not-a-uuid"},
        headers=hdrs_a,
    )
    assert r_bad_nid.status_code == 200

    r_other_nid = client.get(
        f"/api/matches/{match_a.id}",
        params={"ref": "digest", "nid": str(notif_b.id)},
        headers=hdrs_a,
    )
    assert r_other_nid.status_code == 200
    with SessionLocal() as db:
        nb_db = db.query(Notification).filter(Notification.id == notif_b.id).one()
        assert nb_db.clicked_at is None

    # Cross-user match_id -> 404
    r_cross = client.get(f"/api/matches/{match_b.id}", headers=hdrs_a)
    assert r_cross.status_code == 404


def test_patch_match_status_all_seven_statuses_and_isolation(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, _ = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)

    _, match_a = seed_job_and_match(SessionLocal, user_id=uid_a, status="new", seen_at=None)
    _, match_b = seed_job_and_match(SessionLocal, user_id=uid_b, status="new")

    for target_status in ("saved", "applied", "interviewing", "offer", "rejected", "archived", "new"):
        res = client.patch(
            f"/api/matches/{match_a.id}/status",
            json={"status": target_status},
            headers=hdrs_a,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == str(match_a.id)
        assert body["status"] == target_status
        assert body["seen_at"] is not None

        with SessionLocal() as db:
            m_db = db.query(UserJobMatch).filter(UserJobMatch.id == match_a.id).one()
            assert m_db.status == target_status
            assert m_db.seen_at is not None

    r_bad = client.patch(
        f"/api/matches/{match_a.id}/status",
        json={"status": "hired_immediately"},
        headers=hdrs_a,
    )
    assert r_bad.status_code == 422

    r_cross = client.patch(
        f"/api/matches/{match_b.id}/status",
        json={"status": "saved"},
        headers=hdrs_a,
    )
    assert r_cross.status_code == 404
    with SessionLocal() as db:
        mb_db = db.query(UserJobMatch).filter(UserJobMatch.id == match_b.id).one()
        assert mb_db.status == "new"


# =========================================================================== #
# 5. Notifications (F11)                                                      #
# =========================================================================== #


def test_notifications_list_read_read_all_and_isolation(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, email_b = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)
    hdrs_b = auth_headers(uid_b, email_b)

    now = _utcnow()
    n_a_old_read = seed_notification(
        SessionLocal, user_id=uid_a, sent_at=now - timedelta(hours=3), read_at=now - timedelta(hours=2)
    )
    n_a_mid = seed_notification(SessionLocal, user_id=uid_a, sent_at=now - timedelta(hours=2), read_at=None)
    n_a_new = seed_notification(SessionLocal, user_id=uid_a, sent_at=now - timedelta(hours=1), read_at=None)
    n_b_1 = seed_notification(SessionLocal, user_id=uid_b, sent_at=now, read_at=None)
    n_b_2 = seed_notification(SessionLocal, user_id=uid_b, sent_at=now - timedelta(minutes=5), read_at=None)

    r_list = client.get("/api/notifications", headers=hdrs_a)
    assert r_list.status_code == 200
    d_list = r_list.json()
    assert d_list["total"] == 3
    assert d_list["unread_count"] == 2
    assert [item["id"] for item in d_list["items"]] == [
        str(n_a_new.id),
        str(n_a_mid.id),
        str(n_a_old_read.id),
    ]

    r_unread = client.get(
        "/api/notifications",
        params={"unread_only": True, "limit": 1, "offset": 0},
        headers=hdrs_a,
    )
    assert r_unread.status_code == 200
    assert r_unread.json()["total"] == 2
    assert r_unread.json()["unread_count"] == 2
    assert len(r_unread.json()["items"]) == 1
    assert r_unread.json()["items"][0]["id"] == str(n_a_new.id)

    # Mark single read
    r_one = client.patch(f"/api/notifications/{n_a_new.id}/read", headers=hdrs_a)
    assert r_one.status_code == 200
    assert r_one.json()["id"] == str(n_a_new.id)
    assert r_one.json()["read_at"] is not None

    # Cross-user read -> 404
    r_cross = client.patch(f"/api/notifications/{n_b_1.id}/read", headers=hdrs_a)
    assert r_cross.status_code == 404

    # Mark all read for User A ONLY
    r_all = client.post("/api/notifications/read-all", headers=hdrs_a)
    assert r_all.status_code == 200
    assert r_all.json()["updated"] == 1

    r_after_a = client.get("/api/notifications", headers=hdrs_a)
    assert r_after_a.json()["unread_count"] == 0

    # User B's unread notifications remain untouched
    r_after_b = client.get("/api/notifications", headers=hdrs_b)
    assert r_after_b.json()["unread_count"] == 2
    with SessionLocal() as db:
        assert db.query(Notification).filter(Notification.id == n_b_1.id).one().read_at is None
        assert db.query(Notification).filter(Notification.id == n_b_2.id).one().read_at is None


# =========================================================================== #
# 6. Account Pause, Export & Delete (F12)                                     #
# =========================================================================== #


def test_account_pause_toggle_and_explicit(api_env):
    client, SessionLocal = api_env
    uid, email = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs = auth_headers(uid, email)

    # Toggle active -> paused
    r1 = client.post("/api/account/pause", json={}, headers=hdrs)
    assert r1.status_code == 200
    assert r1.json()["status"] == "paused"

    # Toggle paused -> active
    r2 = client.post("/api/account/pause", json={}, headers=hdrs)
    assert r2.status_code == 200
    assert r2.json()["status"] == "active"

    # Explicit paused=True / paused=False
    r3 = client.post("/api/account/pause", json={"paused": True}, headers=hdrs)
    assert r3.status_code == 200
    assert r3.json()["status"] == "paused"

    r4 = client.post("/api/account/pause", json={"paused": False}, headers=hdrs)
    assert r4.status_code == 200
    assert r4.json()["status"] == "active"


def test_account_export_includes_only_own_data_and_never_exposes_encrypted_key(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, email_b = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)

    with SessionLocal() as db:
        db.add(UserProfile(user_id=uid_a, headline="User A Profile", skills=["Python"]))
        db.add(UserPreference(user_id=uid_a, target_roles=["SWE Intern"]))
        db.add(
            UserApiKey(
                id=uuid.uuid4(),
                user_id=uid_a,
                provider="groq",
                encrypted_key="gAAAAAB_TOP_SECRET_CIPHERTEXT_USER_A",
                last4="9876",
                validated_at=_utcnow(),
            )
        )
        db.add(
            CompanySuggestion(
                id=uuid.uuid4(),
                user_id=uid_a,
                name_or_url="https://coolstartup.example/careers",
                status="open",
            )
        )
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=uid_a,
                date=_utcnow().date(),
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=2,
                tokens_in=500,
                tokens_out=200,
            )
        )
        # User B data that must NOT leak
        db.add(UserProfile(user_id=uid_b, headline="User B Secret Profile", skills=["Rust"]))
        db.add(
            UserApiKey(
                id=uuid.uuid4(),
                user_id=uid_b,
                provider="groq",
                encrypted_key="gAAAAAB_TOP_SECRET_CIPHERTEXT_USER_B",
                last4="1111",
            )
        )
        db.commit()

    seed_job_and_match(SessionLocal, user_id=uid_a, title="User A Match")
    seed_job_and_match(SessionLocal, user_id=uid_b, title="User B Match")
    seed_notification(SessionLocal, user_id=uid_a, payload={"msg": "For A"})
    seed_notification(SessionLocal, user_id=uid_b, payload={"msg": "For B"})

    res = client.get("/api/account/export", headers=hdrs_a)
    assert res.status_code == 200
    disp = res.headers.get("content-disposition", "")
    assert "attachment" in disp.lower()
    assert "internship-agent-export.json" in disp

    raw_text = res.text
    assert "encrypted_key" not in raw_text
    assert "gAAAAAB_TOP_SECRET_CIPHERTEXT" not in raw_text
    assert str(uid_b) not in raw_text
    assert email_b not in raw_text

    data = json.loads(raw_text)
    for section in (
        "user",
        "profile",
        "preferences",
        "matches",
        "notifications",
        "company_suggestions",
        "llm_usage",
        "api_keys",
    ):
        assert section in data

    assert data["user"]["id"] == str(uid_a)
    assert data["profile"]["headline"] == "User A Profile"
    assert len(data["matches"]) == 1
    assert len(data["notifications"]) == 1
    assert len(data["company_suggestions"]) == 1
    assert len(data["llm_usage"]) == 1
    assert len(data["api_keys"]) == 1
    assert data["api_keys"][0]["provider"] == "groq"
    assert data["api_keys"][0]["last4"] == "9876"
    assert "validated_at" in data["api_keys"][0]
    assert "encrypted_key" not in data["api_keys"][0]


def test_account_delete_anonymizes_usage_deletes_user_rows_and_calls_supabase_admin(api_env):
    client, SessionLocal = api_env
    uid_a, email_a = seed_user(SessionLocal, status="active", onboarding_step=8)
    uid_b, _ = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs_a = auth_headers(uid_a, email_a)

    usage_a_id = uuid.uuid4()
    usage_b_id = uuid.uuid4()
    with SessionLocal() as db:
        db.add(UserProfile(user_id=uid_a, headline="To Delete"))
        db.add(UserPreference(user_id=uid_a, target_roles=["Intern"]))
        db.add(
            UserApiKey(
                id=uuid.uuid4(),
                user_id=uid_a,
                provider="groq",
                encrypted_key="gAAAAAB_DEL_A",
                last4="4321",
            )
        )
        db.add(
            CompanySuggestion(
                id=uuid.uuid4(),
                user_id=uid_a,
                name_or_url="https://suggest-a.example",
                status="open",
            )
        )
        db.add(
            LlmUsage(
                id=usage_a_id,
                user_id=uid_a,
                date=_utcnow().date(),
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=3,
                tokens_in=900,
                tokens_out=300,
            )
        )

        # User B rows
        db.add(UserProfile(user_id=uid_b, headline="Keep User B"))
        db.add(UserPreference(user_id=uid_b, target_roles=["SWE"]))
        db.add(
            UserApiKey(
                id=uuid.uuid4(),
                user_id=uid_b,
                provider="groq",
                encrypted_key="gAAAAAB_KEEP_B",
                last4="8888",
            )
        )
        db.add(
            CompanySuggestion(
                id=uuid.uuid4(),
                user_id=uid_b,
                name_or_url="https://suggest-b.example",
                status="open",
            )
        )
        db.add(
            LlmUsage(
                id=usage_b_id,
                user_id=uid_b,
                date=_utcnow().date(),
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=1,
                tokens_in=100,
                tokens_out=50,
            )
        )
        db.commit()

    seed_job_and_match(SessionLocal, user_id=uid_a, title="Match A")
    seed_job_and_match(SessionLocal, user_id=uid_b, title="Match B")
    seed_notification(SessionLocal, user_id=uid_a)
    seed_notification(SessionLocal, user_id=uid_b)

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        supa_route = mock.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{uid_a}").mock(
            return_value=httpx.Response(200, json={})
        )
        res = client.delete("/api/account", headers=hdrs_a)

    assert res.status_code == 200
    assert res.json()["deleted"] is True
    assert supa_route.call_count == 1
    sent_headers = {k.lower(): v for k, v in supa_route.calls[0].request.headers.items()}
    assert (
        sent_headers.get("apikey") == SUPABASE_SERVICE_ROLE
        or sent_headers.get("authorization") == f"Bearer {SUPABASE_SERVICE_ROLE}"
    )

    with SessionLocal() as db:
        assert db.query(User).filter(User.id == uid_a).first() is None
        assert db.query(UserProfile).filter(UserProfile.user_id == uid_a).count() == 0
        assert db.query(UserPreference).filter(UserPreference.user_id == uid_a).count() == 0
        assert db.query(UserJobMatch).filter(UserJobMatch.user_id == uid_a).count() == 0
        assert db.query(UserApiKey).filter(UserApiKey.user_id == uid_a).count() == 0
        assert db.query(Notification).filter(Notification.user_id == uid_a).count() == 0
        assert db.query(CompanySuggestion).filter(CompanySuggestion.user_id == uid_a).count() == 0

        # LlmUsage preserved for telemetry with user_id anonymized to None
        anon_usage = db.query(LlmUsage).filter(LlmUsage.id == usage_a_id).one()
        assert anon_usage.user_id is None
        assert anon_usage.tokens_in == 900

        # User B untouched
        assert db.query(User).filter(User.id == uid_b).first() is not None
        assert db.query(UserProfile).filter(UserProfile.user_id == uid_b).count() == 1
        assert db.query(UserPreference).filter(UserPreference.user_id == uid_b).count() == 1
        assert db.query(UserJobMatch).filter(UserJobMatch.user_id == uid_b).count() == 1
        assert db.query(UserApiKey).filter(UserApiKey.user_id == uid_b).count() == 1
        assert db.query(Notification).filter(Notification.user_id == uid_b).count() == 1
        assert db.query(CompanySuggestion).filter(CompanySuggestion.user_id == uid_b).count() == 1
        assert db.query(LlmUsage).filter(LlmUsage.id == usage_b_id).one().user_id == uid_b


def test_account_delete_works_when_supabase_admin_unconfigured(api_env, monkeypatch):
    client, SessionLocal = api_env
    monkeypatch.setattr(settings, "supabase_url", None)
    monkeypatch.setattr(settings, "supabase_service_role_key", None)

    uid, email = seed_user(SessionLocal, status="active", onboarding_step=8)
    hdrs = auth_headers(uid, email)

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        res = client.delete("/api/account", headers=hdrs)
        assert len(mock.calls) == 0

    assert res.status_code == 200
    assert res.json()["deleted"] is True
    with SessionLocal() as db:
        assert db.query(User).filter(User.id == uid).first() is None


# =========================================================================== #
# 7. Tier 4 End-to-End Real-World Invited Student Journey                     #
# =========================================================================== #


def test_e2e_invited_student_onboarding_to_offer_and_account_deletion(api_env):
    client, SessionLocal = api_env
    uid = uuid.uuid4()
    email = "student.journey@example.edu"
    hdrs = auth_headers(uid, email, name="Maya Student")

    with SessionLocal() as db:
        db.add(InviteCode(code="PHASE3-E2E", max_uses=5, used_count=0))
        db.commit()
    comp = seed_company(SessionLocal, name="Anthropic Labs", ats_type="greenhouse", status="verified")

    # 1. Pending user auto-provisioned via /api/me, blocked from /api/matches
    r_me_pending = client.get("/api/me", headers=hdrs)
    assert r_me_pending.status_code == 200
    assert r_me_pending.json()["status"] == "pending"
    assert client.get("/api/matches", headers=hdrs).status_code == 403

    # 2. Redeem invite code
    r_redeem = client.post("/api/invites/redeem", json={"code": "PHASE3-E2E"}, headers=hdrs)
    assert r_redeem.status_code == 200
    assert r_redeem.json()["status"] == "active"

    # 3. Walk wizard steps, build profile, preferences, sources, watchlist
    assert client.patch("/api/me/onboarding-step", json={"onboarding_step": 3}, headers=hdrs).status_code == 200
    r_prof = client.put(
        "/api/profile",
        json={
            "headline": "CS Undergrad seeking Summer Internship",
            "skills": ["Python", "TypeScript", "React", "SQL"],
            "education": [{"summary": "B.S. Computer Science"}],
            "experience": [],
            "experience_level": "intern",
        },
        headers=hdrs,
    )
    assert r_prof.status_code == 200

    r_pref = client.put(
        "/api/preferences",
        json={
            "job_types": ["internship"],
            "target_roles": ["Software Engineer Intern"],
            "fields": ["Software Engineering"],
            "locations": ["Remote"],
            "remote_mode": "remote",
            "digest_mode": "both",
        },
        headers=hdrs,
    )
    assert r_pref.status_code == 200
    assert client.put(
        "/api/preferences/sources",
        json={"enabled_sources": ["ats_greenhouse", "remotive"]},
        headers=hdrs,
    ).status_code == 200
    assert client.put(
        "/api/watchlist",
        json={"watchlist_company_ids": [str(comp.id)], "muted_company_ids": []},
        headers=hdrs,
    ).status_code == 200

    # 4. Complete onboarding with privacy acceptance
    r_done = client.post("/api/onboarding/complete", json={"accept_privacy": True}, headers=hdrs)
    assert r_done.status_code == 200
    assert r_done.json()["onboarding_step"] == 8

    # 5. Simulate pipeline match + digest notification delivery
    _, match = seed_job_and_match(
        SessionLocal,
        user_id=uid,
        source_key="ats_greenhouse",
        company_obj=comp,
        title="Software Engineer Intern",
        quick_score=89.0,
        ai_score=92.0,
        ai_reasoning="Strong alignment with Python/React internship profile.",
        status="new",
    )
    digest_notif = seed_notification(
        SessionLocal,
        user_id=uid,
        notif_type="email_digest",
        channel="email",
        payload={"match_ids": [str(match.id)]},
    )

    # 6. Student opens digest link -> match detail -> progresses Kanban to offer
    r_inbox = client.get("/api/matches", headers=hdrs)
    assert r_inbox.status_code == 200
    assert r_inbox.json()["unread_count"] == 1

    r_click = client.get(
        f"/api/matches/{match.id}",
        params={"ref": "digest", "nid": str(digest_notif.id)},
        headers=hdrs,
    )
    assert r_click.status_code == 200

    for st in ("saved", "applied", "interviewing", "offer"):
        r_st = client.patch(f"/api/matches/{match.id}/status", json={"status": st}, headers=hdrs)
        assert r_st.status_code == 200
        assert r_st.json()["status"] == st

    # 7. Export data and permanently delete account
    r_exp = client.get("/api/account/export", headers=hdrs)
    assert r_exp.status_code == 200
    exported = r_exp.json()
    assert exported["matches"][0]["status"] == "offer"

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        supa_del = mock.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{uid}").mock(
            return_value=httpx.Response(200, json={})
        )
        r_del = client.delete("/api/account", headers=hdrs)

    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert supa_del.call_count == 1
    with SessionLocal() as db:
        assert db.query(User).filter(User.id == uid).first() is None
        assert db.query(UserJobMatch).filter(UserJobMatch.user_id == uid).count() == 0
