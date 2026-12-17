"""
Phase 0 tests for db/models.py and db/database.py (T0.3 & T0.5 init_db gating).
"""

from __future__ import annotations

import os
import sys
import warnings
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db.database as db_mod
from db.database import build_engine_url_and_kwargs, get_engine, init_db, reset_engine
from db.models import Base, Job, PipelineRun


def test_models_use_sqlalchemy2_declarative_base_without_warning():
    assert issubclass(Base, DeclarativeBase)
    assert len(Base.metadata.tables) == 16
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _ = Job(
            dedupe_key="1",
            title="Intern",
            company="Acme",
            canonical_url="https://example.com",
            source_key="remotive",
        )
        _ = PipelineRun(trigger="manual")
    moved_warnings = [w for w in caught if "MovedIn20Warning" in w.category.__name__]
    assert moved_warnings == []


def test_build_engine_url_and_kwargs_sqlite():
    url, kwargs = build_engine_url_and_kwargs("sqlite:///:memory:", use_nullpool=True, debug=True)
    assert url == "sqlite:///:memory:"
    assert kwargs["connect_args"] == {"check_same_thread": False}
    assert kwargs["echo"] is True
    assert "pool_size" not in kwargs
    assert "max_overflow" not in kwargs
    assert "poolclass" not in kwargs


def test_build_engine_url_and_kwargs_postgres_web_pool_vs_6543():
    url, kwargs = build_engine_url_and_kwargs(
        "postgres://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
        use_nullpool=False,
    )
    assert url.startswith("postgresql+psycopg://")
    assert kwargs["pool_size"] == 3
    assert kwargs["max_overflow"] == 2
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["pool_recycle"] == 300
    assert kwargs["pool_timeout"] == 15
    assert "poolclass" not in kwargs
    assert kwargs["connect_args"]["connect_timeout"] == 15
    assert kwargs["connect_args"]["sslmode"] == "require"
    assert kwargs["connect_args"]["prepare_threshold"] is None


def test_build_engine_url_and_kwargs_postgres_5432_no_prepare_threshold():
    url, kwargs = build_engine_url_and_kwargs(
        "postgresql+psycopg2://user:pass@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=verify-full",
        use_nullpool=False,
    )
    assert url.startswith("postgresql+psycopg://")
    assert "prepare_threshold" not in kwargs["connect_args"]
    assert "sslmode" not in kwargs["connect_args"]


def test_build_engine_url_and_kwargs_nullpool():
    url, kwargs = build_engine_url_and_kwargs(
        "postgresql://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
        use_nullpool=True,
    )
    assert kwargs["poolclass"] is NullPool
    assert "pool_size" not in kwargs
    assert "max_overflow" not in kwargs
    assert kwargs["connect_args"]["prepare_threshold"] is None


def test_lazy_testing_mode_skips_network_socket_for_unreachable_postgres(monkeypatch):
    reset_engine()
    try:
        monkeypatch.setattr(db_mod.settings, "database_url", "postgresql://invalid:invalid@127.0.0.1:59999/db")
        monkeypatch.setattr(db_mod.settings, "testing", True)
        eng = get_engine()
        assert eng.dialect.name == "postgresql"
        assert db_mod.engine is eng
    finally:
        reset_engine()


def test_postgres_retries_twice_without_ipv6_or_sqlite_fallback(monkeypatch):
    reset_engine()
    sleeps = []
    connect_calls = []

    class FakeFailingEngine:
        def connect(self):
            connect_calls.append(1)
            raise OSError("connection refused")

        def dispose(self):
            pass

    seen_urls = []

    def fake_create_engine(url, **kwargs):
        seen_urls.append(url)
        return FakeFailingEngine()

    try:
        monkeypatch.setattr(
            db_mod.settings,
            "database_url",
            "postgresql://postgres.projref:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
        )
        monkeypatch.setattr(db_mod.settings, "testing", False)
        monkeypatch.delenv("TESTING", raising=False)
        monkeypatch.setattr(db_mod, "create_engine", fake_create_engine)
        monkeypatch.setattr(db_mod.time, "sleep", lambda s: sleeps.append(s))

        with pytest.raises(RuntimeError, match="FATAL: PostgreSQL connection failed after 2 attempts"):
            get_engine()

        assert len(connect_calls) == 2
        assert sleeps == [2]
        assert len(seen_urls) == 1
        assert "db.projref.supabase.co" not in seen_urls[0]
        assert ":6543" in seen_urls[0]
    finally:
        reset_engine()


def test_init_db_gates_create_all_to_sqlite_only(monkeypatch):
    calls = []
    monkeypatch.setattr(db_mod.Base.metadata, "create_all", lambda bind: calls.append(bind))

    monkeypatch.setattr(db_mod, "get_engine", lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")))
    init_db()
    assert calls == []

    sqlite_eng = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))
    monkeypatch.setattr(db_mod, "get_engine", lambda: sqlite_eng)
    init_db()
    assert calls == [sqlite_eng]
