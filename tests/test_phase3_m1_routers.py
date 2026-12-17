"""Focused smoke tests for Phase 3 M1 backend user routers (T3.1) and SQLite embedding NULL fix."""

from __future__ import annotations

import glob
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import fitz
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
from routers import profile as profile_router
from tools import resume_parser

JWT_SECRET = "test-m1-smoke-jwt-secret-at-least-32-chars-long"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
SUPABASE_URL = "https://example.supabase.co"
SUPABASE_SERVICE_ROLE = "test-service-role-key-12345"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ist_today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def _make_token(uid: uuid.UUID, email: str, name: str = "M1 User") -> str:
    return jwt.encode(
        {
            "sub": str(uid),
            "email": email,
            "email_verified": True,
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
            "user_metadata": {"full_name": name},
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def _headers(uid: uuid.UUID, email: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {_make_token(uid, email)}"}


def _make_pdf(text: str, pages: int = 1) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text}\nPage {i + 1}")
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def m1_env(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "testing", True)
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)
    monkeypatch.setattr(settings, "supabase_url", SUPABASE_URL)
    monkeypatch.setattr(settings, "supabase_service_role_key", SUPABASE_SERVICE_ROLE)
    profile_router._resume_limiter._failures.clear()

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
        db.add_all(
            [
                Source(key="ats_greenhouse", display_name="Greenhouse ATS", kind="ats_api", globally_enabled=True, status="healthy", avg_yield=10.0),
                Source(key="remotive", display_name="Remotive", kind="aggregator_api", globally_enabled=True, status="healthy", avg_yield=5.0),
                Source(key="legacy_v2", display_name="Legacy Archive", kind="feed", globally_enabled=False, status="down", avg_yield=0.0),
            ]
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
        yield TestClient(app), TestingSession
    finally:
        profile_router._resume_limiter._failures.clear()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def _seed_user(SessionLocal, *, status: str = "active", email: str | None = None) -> tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    em = email or f"m1-{uid.hex[:8]}@example.com"
    with SessionLocal() as db:
        db.add(User(id=uid, email=em, name="M1 Tester", role="user", status=status, onboarding_step=0))
        db.commit()
    return uid, em


def test_sqlite_embedding_none_queries_as_sql_null(m1_env):
    _, SessionLocal = m1_env
    uid, _ = _seed_user(SessionLocal)
    with SessionLocal() as db:
        db.add(
            UserProfile(
                user_id=uid,
                headline="Test",
                skills=["Python"],
                education=[],
                experience=[],
                experience_level="intern",
                profile_embedding=None,
            )
        )
        db.commit()
        found = db.query(UserProfile).filter(UserProfile.profile_embedding.is_(None)).all()
        assert len(found) == 1
        assert found[0].user_id == uid


def test_profile_onboarding_and_me_privacy_timestamp(m1_env):
    client, SessionLocal = m1_env
    uid, email = _seed_user(SessionLocal)
    hdrs = _headers(uid, email)

    me0 = client.get("/api/me", headers=hdrs)
    assert me0.status_code == 200
    assert me0.json()["privacy_accepted_at"] is None

    assert client.patch("/api/me/onboarding-step", json={"onboarding_step": 4}, headers=hdrs).status_code == 200
    assert client.patch("/api/me/onboarding-step", json={"onboarding_step": 9}, headers=hdrs).status_code == 422

    # Default GET /api/profile
    p0 = client.get("/api/profile", headers=hdrs).json()
    assert p0["has_resume"] is False
    assert p0["experience_level"] == "intern"

    # Seed embedding, then PUT /api/profile resets it to SQL NULL
    with SessionLocal() as db:
        db.add(UserProfile(user_id=uid, headline="Old", skills=[], education=[], experience=[], profile_embedding=[0.1] * 384))
        db.commit()

    p1 = client.put(
        "/api/profile",
        json={"headline": "ML Intern", "skills": ["Python", "PyTorch"], "experience_level": "entry"},
        headers=hdrs,
    )
    assert p1.status_code == 200
    body = p1.json()
    assert "resume_text" not in body
    assert "profile_embedding" not in body
    assert "ML Intern" in body["profile_digest"]

    with SessionLocal() as db:
        assert db.query(UserProfile).filter(UserProfile.user_id == uid, UserProfile.profile_embedding.is_(None)).count() == 1

    # Onboarding complete
    assert client.post("/api/onboarding/complete", json={"accept_privacy": False}, headers=hdrs).status_code == 400
    assert client.post("/api/onboarding/complete", json={"accept_privacy": None}, headers=hdrs).status_code in (400, 422)
    empty_done = client.post("/api/onboarding/complete", json={}, headers=hdrs)
    assert empty_done.status_code == 200
    assert empty_done.json()["onboarding_step"] == 8
    no_body_done = client.post("/api/onboarding/complete", headers=hdrs)
    assert no_body_done.status_code == 200
    assert no_body_done.json()["onboarding_step"] == 8
    done = client.post("/api/onboarding/complete", json={"accept_privacy": True}, headers=hdrs)
    assert done.status_code == 200
    assert done.json()["onboarding_step"] == 8
    assert done.json()["privacy_accepted_at"] is not None

    me1 = client.get("/api/me", headers=hdrs).json()
    assert me1["privacy_accepted_at"] is not None
    with SessionLocal() as db:
        assert db.query(UserPreference).filter(UserPreference.user_id == uid).first() is not None
        assert db.query(AuditLog).filter(AuditLog.actor_id == uid, AuditLog.action == "onboarding.complete").first() is not None


def test_resume_upload_validation_cleanup_groq_fallback_and_reserve(m1_env, monkeypatch):
    client, SessionLocal = m1_env
    uid, email = _seed_user(SessionLocal)
    hdrs = _headers(uid, email)

    before_pdfs = set(glob.glob(os.path.join(tempfile.gettempdir(), "*.pdf")))

    # Reject non-PDF and empty
    assert client.post("/api/profile/resume", files={"file": ("x.pdf", b"not-a-pdf", "application/pdf")}, headers=hdrs).status_code == 400
    assert client.post("/api/profile/resume", files={"file": ("empty.pdf", b"", "application/pdf")}, headers=hdrs).status_code == 400

    # Timeout -> 408
    monkeypatch.setattr(resume_parser, "extract_text_from_pdf", lambda *_a, **_kw: (_ for _ in ()).throw(TimeoutError("too slow")))
    r_to = client.post("/api/profile/resume", files={"file": ("ok.pdf", _make_pdf("Python"), "application/pdf")}, headers=hdrs)
    assert r_to.status_code == 408
    monkeypatch.undo()
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    # Clear limiter after validation tests and test PII stripping + Groq success
    profile_router._resume_limiter._failures.clear()
    monkeypatch.setattr(settings, "groq_api_key", "gsk_smoke_test_key")

    pdf_pii = _make_pdf(
        "Jane Candidate\nEmail: secret.jane@example.com\nPhone: +91 99887 76655\n"
        "Address: 12 Hidden St\nSkills: Python, FastAPI, Docker"
    )
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps({
                        "headline": "Backend Intern",
                        "skills": ["Python", "FastAPI", "Docker"],
                        "education": [{"summary": "B.Tech CS"}],
                        "experience": [{"summary": "API Intern"}],
                        "experience_level": "intern",
                    })}}],
                    "usage": {"prompt_tokens": 150, "completion_tokens": 60},
                },
            )
        )
        r_ok = client.post("/api/profile/resume", files={"file": ("cv.pdf", pdf_pii, "application/pdf")}, headers=hdrs)

    assert r_ok.status_code == 200
    assert r_ok.json()["llm_structured"] is True
    assert groq_route.call_count == 1
    sent_body = groq_route.calls[0].request.content.decode("utf-8", errors="ignore")
    assert "secret.jane@example.com" not in sent_body
    assert "99887 76655" not in sent_body

    # 20% reserve check: seed 160,000 tokens (80% of 200,000) -> Groq skipped
    with SessionLocal() as db:
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=_ist_today(),
                model=settings.groq_model,
                key_source="shared",
                calls=10,
                tokens_in=120_000,
                tokens_out=40_000,
            )
        )
        db.commit()

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_skip = mock.post(GROQ_URL).mock(return_value=httpx.Response(200, json={}))
        r_res = client.post("/api/profile/resume", files={"file": ("cv.pdf", _make_pdf("Python SQL"), "application/pdf")}, headers=hdrs)

    assert r_res.status_code == 200
    assert r_res.json()["llm_structured"] is False
    assert groq_skip.call_count == 0

    # Rate limit triggers 429 on 6th attempt
    r_429 = None
    for _ in range(5):
        r_429 = client.post("/api/profile/resume", files={"file": ("cv.pdf", _make_pdf("Python"), "application/pdf")}, headers=hdrs)
        if r_429.status_code == 429:
            break
    assert r_429 is not None and r_429.status_code == 429

    after_pdfs = set(glob.glob(os.path.join(tempfile.gettempdir(), "*.pdf")))
    assert after_pdfs - before_pdfs == set()


def test_preferences_sources_companies_and_watchlist(m1_env):
    client, SessionLocal = m1_env
    uid, email = _seed_user(SessionLocal)
    hdrs = _headers(uid, email)

    comp = Company(id=uuid.uuid4(), name="Acme AI", domain="acme.ai", ats_type="greenhouse", status="verified", last_job_count=3)
    with SessionLocal() as db:
        db.add(comp)
        db.commit()

    assert client.get("/api/preferences", headers=hdrs).json()["digest_mode"] == "both"
    assert client.put("/api/preferences", json={"remote_mode": "remote", "min_quick_score": 65.0}, headers=hdrs).status_code == 200
    assert client.put("/api/preferences", json={"min_quick_score": 105.0}, headers=hdrs).status_code == 422
    assert client.put("/api/preferences", json={"enabled_sources": ["legacy_v2"]}, headers=hdrs).status_code == 400
    assert client.put("/api/preferences", json={"enabled_sources": ["unknown_src"]}, headers=hdrs).status_code == 400
    assert client.put("/api/preferences", json={"enabled_sources": ["remotive", "legacy_v2"]}, headers=hdrs).status_code == 400
    r_valid_src = client.put(
        "/api/preferences",
        json={"enabled_sources": ["remotive", "ats_greenhouse", "remotive"]},
        headers=hdrs,
    )
    assert r_valid_src.status_code == 200
    assert r_valid_src.json()["enabled_sources"] == ["remotive", "ats_greenhouse"]
    r_empty_src = client.put("/api/preferences", json={"enabled_sources": []}, headers=hdrs)
    assert r_empty_src.status_code == 200
    assert r_empty_src.json()["enabled_sources"] == []

    sources = client.get("/api/sources", headers=hdrs).json()
    keys = [s["key"] for s in sources["sources"]]
    assert "legacy_v2" not in keys
    gh = next(s for s in sources["sources"] if s["key"] == "ats_greenhouse")
    assert gh["company_count"] == 1

    assert client.put("/api/preferences/sources", json={"enabled_sources": ["legacy_v2"]}, headers=hdrs).status_code == 400
    assert client.put("/api/preferences/sources", json={"enabled_sources": ["remotive"]}, headers=hdrs).status_code == 200

    assert client.put("/api/watchlist", json={"watchlist_company_ids": ["bad-uuid"]}, headers=hdrs).status_code == 422
    wl = client.put("/api/watchlist", json={"watchlist_company_ids": [str(comp.id)], "muted_company_ids": []}, headers=hdrs)
    assert wl.status_code == 200
    comps = client.get("/api/companies", params={"q": "Acme"}, headers=hdrs).json()
    assert comps["total"] == 1
    assert comps["watchlist_company_ids"] == [str(comp.id)]


def test_matches_notifications_and_account_lifecycle(m1_env):
    client, SessionLocal = m1_env
    uid_a, email_a = _seed_user(SessionLocal)
    uid_b, _ = _seed_user(SessionLocal)
    hdrs_a = _headers(uid_a, email_a)

    job_id = uuid.uuid4()
    m_a_id = uuid.uuid4()
    m_b_id = uuid.uuid4()
    n_a_id = uuid.uuid4()
    n_b_id = uuid.uuid4()
    usage_a_id = uuid.uuid4()
    invite_id = uuid.uuid4()

    with SessionLocal() as db:
        db.add(
            Job(
                id=job_id,
                dedupe_key="d1",
                canonical_url="https://example.com/1",
                title="AI Intern",
                company="Lab",
                source_key="remotive",
                sources=["remotive"],
            )
        )
        db.add(JobFact(job_id=job_id, required_skills=["Python"], seniority="intern", domain="AI", summary="AI role"))
        db.add(UserJobMatch(id=m_a_id, user_id=uid_a, job_id=job_id, quick_score=85.0, ai_score=91.0, status="new"))
        db.add(UserJobMatch(id=m_b_id, user_id=uid_b, job_id=job_id, quick_score=95.0, status="new"))
        db.add(Notification(id=n_a_id, user_id=uid_a, type="digest", channel="email", payload={"n": 1}, idempotency_key="k1"))
        db.add(Notification(id=n_b_id, user_id=uid_b, type="digest", channel="email", payload={"n": 1}, idempotency_key="k2"))
        db.add(UserApiKey(id=uuid.uuid4(), user_id=uid_a, provider="groq", encrypted_key="gAAAAAB_SECRET", last4="1234"))
        db.add(LlmUsage(id=usage_a_id, user_id=uid_a, date=_ist_today(), model="openai/gpt-oss-120b", key_source="shared", calls=1, tokens_in=100, tokens_out=50))
        db.add(InviteCode(id=invite_id, code="CREATED-BY-A", created_by=uid_a, max_uses=1, used_count=0))
        db.commit()

    # Matches list & isolation
    lst = client.get("/api/matches", headers=hdrs_a).json()
    assert lst["total"] == 1
    assert lst["unread_count"] == 1
    assert lst["next_run_eta"].endswith("Z")

    # Cross-user match -> 404
    assert client.get(f"/api/matches/{m_b_id}", headers=hdrs_a).status_code == 404
    assert client.patch(f"/api/matches/{m_b_id}/status", json={"status": "saved"}, headers=hdrs_a).status_code == 404

    # Digest click tracking
    det = client.get(f"/api/matches/{m_a_id}", params={"ref": "digest", "nid": str(n_a_id)}, headers=hdrs_a)
    assert det.status_code == 200
    with SessionLocal() as db:
        assert db.query(UserJobMatch).filter(UserJobMatch.id == m_a_id).one().seen_at is not None
        assert db.query(Notification).filter(Notification.id == n_a_id).one().clicked_at is not None

    assert client.patch(f"/api/matches/{m_a_id}/status", json={"status": "applied"}, headers=hdrs_a).status_code == 200

    # Notifications
    assert client.patch(f"/api/notifications/{n_b_id}/read", headers=hdrs_a).status_code == 404
    assert client.patch(f"/api/notifications/{n_a_id}/read", headers=hdrs_a).status_code == 200
    assert client.post("/api/notifications/read-all", headers=hdrs_a).json()["updated"] == 0

    # Account pause, export (no encrypted_key), delete (anonymize LlmUsage + Supabase delete)
    assert client.post("/api/account/pause", json={}, headers=hdrs_a).json()["status"] == "paused"
    exp = client.get("/api/account/export", headers=hdrs_a)
    assert exp.status_code == 200
    assert "attachment" in exp.headers.get("content-disposition", "").lower()
    assert "encrypted_key" not in exp.text
    assert "gAAAAAB_SECRET" not in exp.text
    assert exp.json()["api_keys"] == [{"provider": "groq", "last4": "1234", "validated_at": None}]

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        supa_del = mock.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{uid_a}").mock(return_value=httpx.Response(200, json={}))
        r_del = client.delete("/api/account", headers=hdrs_a)

    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert supa_del.call_count == 1
    with SessionLocal() as db:
        assert db.query(User).filter(User.id == uid_a).first() is None
        assert db.query(UserApiKey).filter(UserApiKey.user_id == uid_a).count() == 0
        assert db.query(LlmUsage).filter(LlmUsage.id == usage_a_id).one().user_id is None
        assert db.query(InviteCode).filter(InviteCode.id == invite_id).one().created_by is None
        assert db.query(User).filter(User.id == uid_b).first() is not None
