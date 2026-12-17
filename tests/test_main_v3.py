"""Tests for Phase 1 main.py shell, CORS, health, and v2->v3 migration scripts."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.models import Job, Source, User, UserJobMatch
from main import app
from scripts.export_v2_backup import export_v2_tables
from scripts.migrate_v2_to_v3 import migrate_v2_to_v3


def test_health_aliases_and_api_404():
    client = TestClient(app)
    r1 = client.get("/api/health")
    r2 = client.get("/health")
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["version"] == "3.0.0"

    r_missing = client.get("/api/does-not-exist")
    assert r_missing.status_code == 404
    assert "detail" in r_missing.json()


def test_cors_allows_put_patch_delete(monkeypatch):
    from main import _cors_origins

    # If no origins configured, TestClient still exercises router; check middleware config
    cors_mw = [m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware"]
    assert len(cors_mw) == 1
    methods = cors_mw[0].kwargs["allow_methods"]
    for m in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        assert m in methods


def test_alembic_v2_to_v3_upgrade_and_data_migration(tmp_path, monkeypatch):
    db_path = tmp_path / "v2_to_v3.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from config.settings import settings
    from db.database import reset_engine

    monkeypatch.setattr(settings, "database_url", db_url)
    reset_engine()

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)

    # 1. Start at v2 baseline and insert 3 legacy jobs
    command.upgrade(cfg, "0001_baseline_v2")
    eng = create_engine(db_url)
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    with eng.begin() as conn:
        for idx, (src, st) in enumerate(
            [("linkedin", "saved"), ("remotive", "applied"), ("wellfound", "not_applied")],
            start=1,
        ):
            conn.execute(
                text(
                    "INSERT INTO jobs (job_id, title, company, link, source, scraped_at, updated_at, status) "
                    "VALUES (:jid, :title, :comp, :link, :src, :ts, :ts, :st)"
                ),
                {
                    "jid": f"j-{idx}",
                    "title": f"Intern {idx}",
                    "comp": f"Co {idx}",
                    "link": f"https://example.com/job/{idx}",
                    "src": src,
                    "ts": now,
                    "st": st,
                },
            )

    # 2. Export v2 backup before upgrade
    backup_stats = export_v2_tables(str(tmp_path / "backup"))
    assert backup_stats["jobs"] == 3

    # 3. Upgrade to v3 head (0002 + 0003)
    command.upgrade(cfg, "head")

    SessionLocal = sessionmaker(bind=eng)
    with SessionLocal() as db:
        u1 = User(id=uuid.uuid4(), email="owner@example.com", role="admin", status="active")
        db.add(u1)
        db.commit()

        stats = migrate_v2_to_v3(db, user_email="owner@example.com")
        assert stats["migrated_jobs"] == 3
        assert stats["migrated_matches"] == 3

        jobs = db.query(Job).all()
        assert len(jobs) == 3
        assert any(j.source_key == "legacy_v2" for j in jobs)
        assert any(j.source_key == "remotive" for j in jobs)

        statuses = sorted(m.status for m in db.query(UserJobMatch).all())
        assert statuses == ["applied", "new", "rejected"]

        # Downgrade back to 0001 restores v2 jobs table
    command.downgrade(cfg, "0001_baseline_v2")
    with eng.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM jobs")).scalar_one()
        assert count == 3

    eng.dispose()
    reset_engine()
