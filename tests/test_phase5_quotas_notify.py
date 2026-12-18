"""
tests/test_phase5_quotas_notify.py
----------------------------------
Offline tests for Phase 5: dynamic quota, 80% shared token budget cutoff,
BYO-key bypass in Stage 4 review, `/api/usage` & `/api/keys/groq`, and
idempotent Stage 5 email + in-app digest notifications.
"""

from __future__ import annotations

import uuid

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth.dependencies import get_current_user
from config.settings import settings
from db.database import Base, get_db
from db.models import (
    Job,
    LlmUsage,
    Notification,
    PipelineRun,
    Source,
    User,
    UserApiKey,
    UserJobMatch,
    UserPreference,
    UserProfile,
)
from main import app
from pipeline.notify import run_notify
from pipeline.quota import can_use_shared_budget, compute_dynamic_daily_quota, ist_today
from pipeline.review import run_review
from tools.crypto import encrypt_secret


def _setup_sqlite():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def test_dynamic_quota_and_80_percent_cutoff():
    # 50 users, 200k tokens/day, 900 tokens/review -> floor(0.8 * 200000 / 45000) = 3
    assert compute_dynamic_daily_quota(200_000, 50, tokens_per_review=900, max_cap=20) == 3
    # 1 user, 200k tokens -> capped at 20
    assert compute_dynamic_daily_quota(200_000, 1, tokens_per_review=900, max_cap=20) == 20
    assert compute_dynamic_daily_quota(0, 10) == 0

    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    try:
        today = ist_today()
        assert can_use_shared_budget(db, date_ist=today, daily_limit=1000) is True
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=today,
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=1,
                tokens_in=500,
                tokens_out=300,
            )
        )
        db.commit()
        # 800 / 1000 == 80% -> cutoff reached
        assert can_use_shared_budget(db, date_ist=today, daily_limit=1000) is False
    finally:
        db.close()
        engine.dispose()


def test_byo_key_bypasses_shared_budget_in_run_review(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    fernet_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "key_encryption_secret", fernet_key)
    monkeypatch.setattr(settings, "groq_daily_token_limit", 1000)

    try:
        today = ist_today()
        db.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))
        # Exhaust shared budget (800 / 1000)
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=today,
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=1,
                tokens_in=600,
                tokens_out=200,
            )
        )

        u_shared = User(id=uuid.uuid4(), email="shared@example.com", status="active", onboarding_step=8)
        u_byo = User(id=uuid.uuid4(), email="byo@example.com", status="active", onboarding_step=8)
        db.add_all([u_shared, u_byo])
        db.add_all(
            [
                UserProfile(user_id=u_shared.id, profile_digest="Python intern"),
                UserProfile(user_id=u_byo.id, profile_digest="ML intern"),
                UserApiKey(
                    id=uuid.uuid4(),
                    user_id=u_byo.id,
                    provider="groq",
                    encrypted_key=encrypt_secret("gsk_user_secret_key_1234", secret=fernet_key),
                    last4="1234",
                ),
            ]
        )

        job = Job(
            id=uuid.uuid4(),
            dedupe_key="dk-1",
            canonical_url="https://example.com/1",
            title="AI Intern",
            company="Acme",
            description="x" * 500,
            source_key="ats_greenhouse",
            sources=["ats_greenhouse"],
        )
        db.add(job)
        db.flush()

        m_shared = UserJobMatch(user_id=u_shared.id, job_id=job.id, quick_score=88.0, status="new")
        m_byo = UserJobMatch(user_id=u_byo.id, job_id=job.id, quick_score=88.0, status="new")
        run = PipelineRun(id=uuid.uuid4(), trigger="manual", status="running", stage="review")
        db.add_all([m_shared, m_byo, run])
        db.commit()

        seen_keys = []

        def fake_matcher(resume_text, job_description, api_key=None, **_kwargs):
            seen_keys.append(api_key)
            return {
                "score": 91,
                "reasoning": "Strong fit",
                "key_matches": ["Python"],
                "gaps": [],
                "model": "openai/gpt-oss-120b",
                "tokens_in": 300,
                "tokens_out": 100,
            }

        monkeypatch.setattr("pipeline.review.match_resume_to_job", fake_matcher)

        stats = run_review(db, run.id)
        db.refresh(m_shared)
        db.refresh(m_byo)

        assert stats["reviewed"] == 1
        assert stats["skipped_shared_budget"] == 1
        assert m_shared.ai_score is None
        assert m_byo.ai_score == 91.0
        assert seen_keys == ["gsk_user_secret_key_1234"]
    finally:
        db.close()
        engine.dispose()


def test_usage_and_byo_key_router(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    fernet_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "key_encryption_secret", fernet_key)

    user = User(id=uuid.uuid4(), email="u@example.com", status="active", onboarding_step=8)
    db.add(user)
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user

    def fake_get(url, headers=None, timeout=10.0):
        auth = (headers or {}).get("Authorization", "")
        if "invalid" in auth:
            return httpx.Response(401, json={"error": "invalid"})
        return httpx.Response(200, json={"data": []})

    monkeypatch.setattr("routers.usage.httpx.get", fake_get)

    try:
        with TestClient(app) as client:
            r0 = client.get("/api/usage")
            assert r0.status_code == 200
            assert r0.json()["has_byo_key"] is False

            r_bad_prefix = client.put("/api/keys/groq", json={"api_key": "bad_prefix_12345"})
            assert r_bad_prefix.status_code == 400

            r_bad_auth = client.put("/api/keys/groq", json={"api_key": "gsk_invalid_12345"})
            assert r_bad_auth.status_code == 400

            r_ok = client.put("/api/keys/groq", json={"api_key": "gsk_valid_secret_9876"})
            assert r_ok.status_code == 200
            assert r_ok.json()["has_byo_key"] is True
            assert r_ok.json()["byo_key_last4"] == "9876"

            r_usage = client.get("/api/usage")
            assert r_usage.status_code == 200
            body = r_usage.json()
            assert body["has_byo_key"] is True
            assert body["byo_key_last4"] == "9876"
            assert "gsk_valid_secret" not in str(body)

            r_del = client.delete("/api/keys/groq")
            assert r_del.status_code == 200
            assert r_del.json()["has_byo_key"] is False
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_notify_idempotent_email_and_in_app_digest(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    monkeypatch.setattr(settings, "email_api_key", "re_test_key")
    monkeypatch.setattr(settings, "email_from_address", "digest@example.com")
    monkeypatch.setattr(settings, "app_base_url", "https://app.example.com")

    try:
        db.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))
        user = User(id=uuid.uuid4(), email="student@example.com", name="Priya", status="active", onboarding_step=8)
        db.add(user)
        db.add(UserPreference(user_id=user.id, digest_mode="both"))

        job = Job(
            id=uuid.uuid4(),
            dedupe_key="dk-notify",
            canonical_url="https://example.com/job",
            title="Data Intern",
            company="Linear",
            location="Remote",
            source_key="ats_greenhouse",
            sources=["ats_greenhouse"],
        )
        db.add(job)
        db.flush()

        match = UserJobMatch(user_id=user.id, job_id=job.id, quick_score=85.0, ai_score=90.0, status="new")
        run = PipelineRun(id=uuid.uuid4(), trigger="cron", status="running", stage="notify")
        db.add_all([match, run])
        db.commit()

        sent_payloads = []

        def fake_post(url, headers=None, json=None, timeout=15.0):
            sent_payloads.append(json)
            return httpx.Response(200, json={"id": "email-1"})

        monkeypatch.setattr("tools.digest_mailer.httpx.post", fake_post)

        res1 = run_notify(db, run.id)
        assert res1["notified_users"] == 1
        assert res1["notifications_created"] == 2
        assert res1["emails_sent"] == 1
        assert len(sent_payloads) == 1
        assert "?ref=digest&amp;nid=" in sent_payloads[0]["html"]
        assert "?ref=digest&nid=" in sent_payloads[0]["text"]

        # Rerun with same run_id must not double-send
        res2 = run_notify(db, run.id)
        assert res2["notifications_created"] == 0
        assert len(sent_payloads) == 1
        assert db.query(Notification).count() == 2
    finally:
        db.close()
        engine.dispose()
