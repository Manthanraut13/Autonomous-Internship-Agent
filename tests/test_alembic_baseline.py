"""
Phase 0 tests for Alembic configuration and 0001_baseline_v2 migration (T0.5).
"""

from __future__ import annotations

import os
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _make_alembic_config() -> Config:
    return Config(os.path.join(REPO_ROOT, "alembic.ini"))


def test_alembic_sqlite_roundtrip_and_schema_check(tmp_path, monkeypatch):
    db_file = tmp_path / "alembic_roundtrip.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _make_alembic_config()

    # 1. Upgrade to v2 baseline
    command.upgrade(cfg, "0001_baseline_v2")

    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        tables = set(insp.get_table_names())
        assert {"jobs", "pipeline_runs", "alembic_version"} <= tables

        job_cols = {col["name"] for col in insp.get_columns("jobs")}
        expected_job_cols = {
            "id",
            "job_id",
            "title",
            "company",
            "location",
            "description",
            "link",
            "apply_url",
            "source",
            "posted_at",
            "scraped_at",
            "updated_at",
            "match_score",
            "match_reasoning",
            "semantic_score",
            "role_type",
            "work_mode",
            "status",
        }
        assert job_cols == expected_job_cols

        job_indexes = {idx["name"] for idx in insp.get_indexes("jobs")}
        assert {"ix_jobs_job_id", "ix_jobs_company", "ix_jobs_source", "ix_jobs_status"} <= job_indexes

        unique_constraints = {uc["name"] for uc in insp.get_unique_constraints("jobs")}
        assert "uq_job_id_source" in unique_constraints

        run_cols = {col["name"] for col in insp.get_columns("pipeline_runs")}
        assert run_cols == {
            "id",
            "started_at",
            "completed_at",
            "status",
            "jobs_found",
            "jobs_matched",
            "email_sent",
            "whatsapp_sent",
            "csv_path",
            "source",
        }
    finally:
        eng.dispose()

    # 2. Upgrade to head (v3 multi-user schema) and verify all 16 tables + preserved legacy tables
    command.upgrade(cfg, "head")
    eng_head = create_engine(db_url)
    try:
        from db.models import Base

        head_tables = set(inspect(eng_head).get_table_names())
        assert set(Base.metadata.tables.keys()) <= head_tables
        assert {"jobs_v2_legacy", "pipeline_runs_v2_legacy"} <= head_tables
    finally:
        eng_head.dispose()

    # 3. Downgrade to base drops both tables
    command.downgrade(cfg, "base")
    eng_after_down = create_engine(db_url)
    try:
        tables_after_down = set(inspect(eng_after_down).get_table_names())
        assert "jobs" not in tables_after_down
        assert "pipeline_runs" not in tables_after_down
    finally:
        eng_after_down.dispose()

    # 4. Upgrade back to head succeeds cleanly
    command.upgrade(cfg, "head")
    eng_final = create_engine(db_url)
    try:
        assert {"jobs", "pipeline_runs"} <= set(inspect(eng_final).get_table_names())
    finally:
        eng_final.dispose()


def test_alembic_offline_sql_handles_percent_encoded_password(monkeypatch):
    """URL-encoded passwords containing %40 must never crash ConfigParser."""
    from config.settings import settings

    monkeypatch.setenv("USE_PGVECTOR", "false")
    monkeypatch.setattr(settings, "use_pgvector", False)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://postgres.ref:p%40ss%25word@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
    )
    cfg = _make_alembic_config()
    command.upgrade(cfg, "head", sql=True)
