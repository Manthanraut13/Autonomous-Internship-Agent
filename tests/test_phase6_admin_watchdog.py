"""
tests/test_phase6_admin_watchdog.py
-----------------------------------
Offline tests for Phase 6: watchdog alerts (stopped pipeline, down source,
80% token budget), admin RBAC enforcement, and all `/api/admin/*` endpoints.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth.dependencies import get_current_user
from config.settings import settings
from db.database import Base, get_db
from db.models import (
    CompanySuggestion,
    LlmUsage,
    PipelineEvent,
    PipelineRun,
    Source,
    User,
    UserPreference,
)
from main import app
from pipeline.quota import ist_today
from pipeline.watchdog import evaluate_alerts, run_watchdog


def _setup_sqlite():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def test_watchdog_triggers_all_three_alerts(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    monkeypatch.setattr(settings, "groq_daily_token_limit", 1000)
    monkeypatch.setattr(settings, "admin_emails", ["admin@example.com"])

    try:
        old_time = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=30)
        db.add(
            PipelineRun(
                id=uuid.uuid4(),
                trigger="cron",
                status="success",
                stage="notify",
                started_at=old_time - timedelta(minutes=10),
                finished_at=old_time,
            )
        )
        db.add(
            Source(
                key="ats_recruitee",
                display_name="Recruitee ATS",
                kind="ats_api",
                globally_enabled=True,
                status="down",
                consecutive_failures=3,
            )
        )
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=ist_today(),
                model="openai/gpt-oss-120b",
                key_source="shared",
                calls=2,
                tokens_in=600,
                tokens_out=250,
            )
        )
        db.commit()

        report = evaluate_alerts(db)
        codes = {a["code"] for a in report["alerts"]}
        assert "missed_run" in codes
        assert "source_down" in codes
        assert "token_budget_80" in codes

        sent = []
        monkeypatch.setattr(
            "pipeline.watchdog.send_digest_email",
            lambda to_email, subject, html_body, text_body: (sent.append(to_email) or ("sent", None)),
        )
        out = run_watchdog(db, notify_admin=True)
        assert out["emailed"] == 1
        assert sent == ["admin@example.com"]
    finally:
        db.close()
        engine.dispose()


def test_admin_rbac_and_endpoints(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()

    admin_user = User(id=uuid.uuid4(), email="admin@example.com", role="admin", status="active", onboarding_step=8)
    regular_user = User(id=uuid.uuid4(), email="user@example.com", role="user", status="active", onboarding_step=8)
    db.add_all([admin_user, regular_user])
    db.add(UserPreference(user_id=regular_user.id, target_roles=["SWE Intern"], digest_mode="both"))
    db.add(Source(key="ats_greenhouse", display_name="Greenhouse ATS", kind="ats_api", globally_enabled=True, status="down", consecutive_failures=3))
    run = PipelineRun(id=uuid.uuid4(), trigger="manual", status="success", stage="notify")
    db.add(run)
    db.flush()
    db.add(PipelineEvent(run_id=run.id, level="INFO", stage="ingest", message="fetched=10"))
    sug = CompanySuggestion(id=uuid.uuid4(), user_id=regular_user.id, name_or_url="https://example.org/careers", status="open")
    db.add(sug)
    db.commit()

    current = {"user": regular_user}

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]

    try:
        with TestClient(app) as client:
            # Non-admin blocked
            assert client.get("/api/admin/overview").status_code == 403
            assert client.get("/api/admin/users").status_code == 403
            assert client.get("/api/admin/invites").status_code == 403

            # Admin allowed
            current["user"] = admin_user
            ov = client.get("/api/admin/overview")
            assert ov.status_code == 200
            assert ov.json()["signups_total"] == 2

            # Users + status + read-only prefs
            assert client.get("/api/admin/users").status_code == 200
            assert client.patch(f"/api/admin/users/{regular_user.id}/status", json={"status": "paused"}).status_code == 200
            prefs = client.get(f"/api/admin/users/{regular_user.id}/preferences")
            assert prefs.status_code == 200
            assert prefs.json()["preferences"]["target_roles"] == ["SWE Intern"]

            # Invites create + list + revoke
            inv = client.post("/api/admin/invites", json={"max_uses": 3, "note": "Beta"})
            assert inv.status_code == 200
            inv_id = inv.json()["id"]
            assert client.get("/api/admin/invites").json()["total"] == 1
            assert client.post(f"/api/admin/invites/{inv_id}/revoke").json()["revoked"] is True

            # Sources toggle + probe
            assert client.patch("/api/admin/sources/ats_greenhouse", json={"globally_enabled": True}).status_code == 200
            probe = client.post("/api/admin/sources/ats_greenhouse/probe")
            assert probe.status_code == 200
            assert probe.json()["status"] == "healthy"

            # CSV import & suggestion review
            imp = client.post("/api/admin/companies/import", json={"csv_text": "name,careers_url\nAcme,https://acme.com/jobs\n"})
            assert imp.status_code == 200
            assert imp.json()["imported"] == 1
            assert client.post(f"/api/admin/suggestions/{sug.id}/review", json={"action": "reject"}).json()["status"] == "rejected"

            # Runs, events (JSON + SSE), trigger
            assert client.get("/api/admin/runs").status_code == 200
            assert len(client.get(f"/api/admin/runs/{run.id}/events").json()["items"]) == 1
            sse = client.get(f"/api/admin/runs/{run.id}/events?stream=true")
            assert sse.status_code == 200
            assert "text/event-stream" in sse.headers["content-type"]

            monkeypatch.setattr(settings, "github_dispatch_token", "ghp_test")
            monkeypatch.setattr(settings, "github_repo", "owner/repo")
            monkeypatch.setattr("routers.admin.httpx.post", lambda *a, **kw: httpx.Response(204))
            assert client.post("/api/admin/runs/trigger").json()["triggered"] is True

            # LLM usage, infra, audit
            assert client.get("/api/admin/llm-usage").status_code == 200
            assert client.get("/api/admin/infra").status_code == 200
            assert len(client.get("/api/admin/audit").json()["items"]) >= 3
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
