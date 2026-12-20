"""
tests/test_phase7_hardening.py
------------------------------
Phase 7 security, upload fuzzing, rate-limit, backup/restore, and failure
drill tests (§10, §14).
"""

from __future__ import annotations

import uuid

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth.dependencies import get_current_user
from config.settings import settings
from db.database import Base, get_db
from db.models import (
    Job,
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
from pipeline.review import run_review
from routers.usage import _key_update_limiter
from scripts.backup_export import export_backup_json, restore_backup_json


def _setup_sqlite():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def test_security_headers_and_cross_user_isolation():
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()

    u_a = User(id=uuid.uuid4(), email="a@example.com", role="user", status="active", onboarding_step=8)
    u_b = User(id=uuid.uuid4(), email="b@example.com", role="user", status="active", onboarding_step=8)
    db.add_all([u_a, u_b])
    db.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))
    job = Job(
        id=uuid.uuid4(),
        dedupe_key="dk-iso",
        canonical_url="https://example.com/1",
        title="SWE Intern",
        company="Acme",
        source_key="ats_greenhouse",
        sources=["ats_greenhouse"],
    )
    db.add(job)
    db.flush()
    m_b = UserJobMatch(id=uuid.uuid4(), user_id=u_b.id, job_id=job.id, quick_score=80.0, status="new")
    db.add(m_b)
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: u_a

    try:
        with TestClient(app) as client:
            health = client.get("/api/health")
            assert health.status_code == 200
            assert health.headers.get("x-content-type-options") == "nosniff"
            assert health.headers.get("x-frame-options") == "DENY"
            assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

            # User A cannot read or mutate User B's match or access admin
            assert client.get(f"/api/matches/{m_b.id}").status_code == 404
            assert client.patch(f"/api/matches/{m_b.id}/status", json={"status": "saved"}).status_code == 404
            assert client.get("/api/admin/overview").status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_upload_fuzzing_and_key_rate_limiting(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    user = User(id=uuid.uuid4(), email="fuzz@example.com", role="user", status="active", onboarding_step=2)
    db.add(user)
    db.commit()
    _key_update_limiter.reset(str(user.id))

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr("routers.usage.httpx.get", lambda *a, **kw: httpx.Response(401))

    try:
        with TestClient(app) as client:
            # 1. Fuzz non-PDF magic bytes
            r1 = client.post(
                "/api/profile/resume",
                files={"file": ("evil.pdf", b"MZ\x90\x00not a pdf", "application/pdf")},
            )
            assert r1.status_code == 400

            # 2. Fuzz empty payload
            r2 = client.post(
                "/api/profile/resume",
                files={"file": ("empty.pdf", b"", "application/pdf")},
            )
            assert r2.status_code == 400

            # 3. Fuzz corrupted/truncated PDF header
            r3 = client.post(
                "/api/profile/resume",
                files={"file": ("corrupt.pdf", b"%PDF-1.4\n%%corrupted", "application/pdf")},
            )
            assert r3.status_code == 400

            # 4. Rate limit on PUT /api/keys/groq after 10 attempts
            for _ in range(10):
                resp = client.put("/api/keys/groq", json={"api_key": "gsk_invalid_test_12345"})
                assert resp.status_code == 400
            r_limited = client.put("/api/keys/groq", json={"api_key": "gsk_invalid_test_12345"})
            assert r_limited.status_code == 429
    finally:
        _key_update_limiter.reset(str(user.id))
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_failure_drills_groq_and_email_down(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    monkeypatch.setattr(settings, "email_api_key", "re_test_key")
    monkeypatch.setattr(settings, "email_from_address", "digest@example.com")

    try:
        db.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))
        user = User(id=uuid.uuid4(), email="drill@example.com", status="active", onboarding_step=8)
        db.add(user)
        db.add(UserProfile(user_id=user.id, profile_digest="Python intern"))
        db.add(UserPreference(user_id=user.id, digest_mode="both"))

        job = Job(
            id=uuid.uuid4(),
            dedupe_key="dk-drill",
            canonical_url="https://example.com/drill",
            title="Backend Intern",
            company="DrillCo",
            description="x" * 500,
            source_key="ats_greenhouse",
            sources=["ats_greenhouse"],
        )
        db.add(job)
        db.flush()
        match = UserJobMatch(user_id=user.id, job_id=job.id, quick_score=82.0, status="new")
        run = PipelineRun(id=uuid.uuid4(), trigger="cron", status="running", stage="review")
        db.add_all([match, run])
        db.commit()

        # Drill 1: Groq raises 429 error -> run_review degrades gracefully
        def fail_groq(*_a, **_kw):
            raise RuntimeError("429 Too Many Requests")

        monkeypatch.setattr("pipeline.review.match_resume_to_job", fail_groq)
        rev = run_review(db, run.id)
        assert rev["reviewed"] == 0

        # Drill 2: Email provider returns HTTP 500 -> recorded as failed, in-app still sent, no double-send
        monkeypatch.setattr(
            "tools.digest_mailer.httpx.post",
            lambda *a, **kw: httpx.Response(500, text="upstream outage"),
        )
        n1 = run_notify(db, run.id)
        assert n1["emails_failed"] == 1
        assert n1["notifications_created"] == 2
        email_row = db.query(Notification).filter(Notification.channel == "email").first()
        assert email_row.status == "failed"
        assert "500" in (email_row.error or "")

        n2 = run_notify(db, run.id)
        assert n2["notifications_created"] == 0
    finally:
        db.close()
        engine.dispose()


def test_backup_export_and_restore_round_trip():
    engine1, Session1 = _setup_sqlite()
    engine2, Session2 = _setup_sqlite()
    db1 = Session1()
    db2 = Session2()

    try:
        db1.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))
        db2.add(Source(key="ats_greenhouse", display_name="GH", kind="ats_api"))

        u = User(id=uuid.uuid4(), email="backup@example.com", name="Tester", status="active", onboarding_step=8)
        db1.add(u)
        db1.add(UserProfile(user_id=u.id, headline="CS Student", skills=["Python"]))
        db1.add(UserPreference(user_id=u.id, target_roles=["SWE Intern"]))
        db1.add(
            UserApiKey(
                id=uuid.uuid4(),
                user_id=u.id,
                provider="groq",
                encrypted_key="secret-ciphertext-must-not-export",
                last4="1234",
            )
        )
        job = Job(
            id=uuid.uuid4(),
            dedupe_key="dk-bkp",
            canonical_url="https://example.com/bkp",
            title="SWE Intern",
            company="BackupCo",
            source_key="ats_greenhouse",
            sources=["ats_greenhouse"],
        )
        db1.add(job)
        db1.flush()
        db1.add(UserJobMatch(id=uuid.uuid4(), user_id=u.id, job_id=job.id, quick_score=90.0, status="saved"))
        db1.commit()

        exported = export_backup_json(db1)
        assert "secret-ciphertext-must-not-export" not in str(exported)
        assert len(exported["users"]) == 1
        assert len(exported["user_job_matches"]) == 1

        counts = restore_backup_json(db2, exported)
        assert counts["users"] == 1
        assert counts["jobs"] == 1
        assert counts["matches"] == 1
        # Idempotent second restore
        counts2 = restore_backup_json(db2, exported)
        assert counts2["users"] == 0
    finally:
        db1.close()
        db2.close()
        engine1.dispose()
        engine2.dispose()
