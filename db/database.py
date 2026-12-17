"""
db/database.py
--------------
Database engine, session factory, table initialisation, and FastAPI
dependency injection for the Autonomous Internship Agent.

Phase 0 (T0.3 & T0.5):
- Lazy, test-safe engine initialisation (importing db.database never opens a
  network socket).
- Web connection pooling (pool_size=3, max_overflow=2, pool_pre_ping=True,
  pool_recycle=300, pool_timeout=15) and opt-in NullPool via DB_USE_NULLPOOL=1.
- psycopg v3 prepared-statement disablement (prepare_threshold=None) when
  Supabase transaction pooler port :6543 is present.
- 2-attempt initial connectivity retry (2s backoff) without IPv6 direct-host
  or SQLite silent fallback.
- init_db() runs Base.metadata.create_all() only for SQLite; PostgreSQL schema
  is managed by Alembic.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Generator, Optional, Tuple

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from config.settings import settings
from db.models import Base

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Engine URL & Kwargs Builder (shared with alembic/env.py)                     #
# --------------------------------------------------------------------------- #

def build_engine_url_and_kwargs(
    db_url: str,
    *,
    use_nullpool: bool = False,
    debug: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """
    Normalize a database URL and return `(url, create_engine_kwargs)` suitable
    for SQLite or PostgreSQL (including Supabase pooler port :6543).

    Args:
        db_url: Raw SQLAlchemy database URL.
        use_nullpool: When True on PostgreSQL, use NullPool (recommended for
            short-lived CLI/matrix worker jobs and Alembic).
        debug: Enable SQLAlchemy SQL echo logging.

    Returns:
        Tuple[str, Dict[str, Any]]: Normalized URL and kwargs for create_engine.
    """
    if db_url.startswith("sqlite"):
        return db_url, {
            "connect_args": {"check_same_thread": False},
            "echo": debug,
            "future": True,
        }

    if db_url.startswith(("postgresql", "postgres://")):
        normalized_url = db_url
        if normalized_url.startswith("postgres://"):
            normalized_url = "postgresql+psycopg://" + normalized_url[len("postgres://"):]
        elif normalized_url.startswith("postgresql://"):
            normalized_url = "postgresql+psycopg://" + normalized_url[len("postgresql://"):]
        elif normalized_url.startswith("postgresql+psycopg2://"):
            normalized_url = "postgresql+psycopg://" + normalized_url[len("postgresql+psycopg2://"):]

        connect_args: Dict[str, Any] = {"connect_timeout": 15}
        if "sslmode" not in normalized_url:
            connect_args["sslmode"] = "require"

        # Supabase transaction pooler (:6543) does not support server-side
        # prepared statements; psycopg v3 disables them with prepare_threshold=None.
        if ":6543" in normalized_url and normalized_url.startswith("postgresql+psycopg://"):
            connect_args["prepare_threshold"] = None

        kwargs: Dict[str, Any] = {
            "connect_args": connect_args,
            "echo": debug,
            "future": True,
            "pool_pre_ping": True,
        }

        if use_nullpool:
            kwargs["poolclass"] = NullPool
        else:
            kwargs.update({
                "pool_size": 3,
                "max_overflow": 2,
                "pool_recycle": 300,
                "pool_timeout": 15,
            })

        return normalized_url, kwargs

    return db_url, {"echo": debug, "future": True}


# --------------------------------------------------------------------------- #
# Lazy Engine Singleton                                                        #
# --------------------------------------------------------------------------- #

_engine: Optional[Engine] = None
_engine_lock = threading.Lock()


def _is_testing_mode() -> bool:
    return bool(
        settings.testing
        or os.getenv("TESTING", "").strip().lower() in ("1", "true", "yes")
    )


def _use_nullpool() -> bool:
    return bool(
        settings.db_use_nullpool
        or os.getenv("DB_USE_NULLPOOL", "").strip().lower() in ("1", "true", "yes")
    )


def _create_engine() -> Engine:
    """Create and optionally probe the SQLAlchemy Engine (lazy, no IPv6/SQLite fallback)."""
    db_url = settings.database_url
    use_nullpool = _use_nullpool()
    normalized_url, engine_kwargs = build_engine_url_and_kwargs(
        db_url,
        use_nullpool=use_nullpool,
        debug=settings.debug,
    )

    eng = create_engine(normalized_url, **engine_kwargs)

    if normalized_url.startswith("sqlite"):
        if ":memory:" not in normalized_url:
            @event.listens_for(eng, "connect")
            def _set_sqlite_pragma(dbapi_conn, _connection_record):
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()
        logger.info("Database engine created → SQLite")
        return eng

    if normalized_url.startswith("postgresql"):
        masked = normalized_url.split("@")[-1] if "@" in normalized_url else normalized_url
        if _is_testing_mode():
            logger.info("Database engine created (TESTING=1, probe skipped) → PostgreSQL (%s)", masked)
            return eng

        last_exc: Optional[Exception] = None
        for attempt in range(1, 3):
            try:
                logger.info("Connecting to PostgreSQL (%s) [attempt %d/2]...", masked, attempt)
                with eng.connect() as conn:
                    conn.execute(text("SELECT 1"))
                logger.info("Database engine created successfully → PostgreSQL (%s)", masked)
                return eng
            except Exception as exc:
                last_exc = exc
                logger.warning("PostgreSQL connection attempt %d/2 to %s failed: %s", attempt, masked, exc)
                if attempt < 2:
                    time.sleep(2)

        eng.dispose()
        raise RuntimeError(
            "FATAL: PostgreSQL connection failed after 2 attempts. "
            "Refusing to fall back to SQLite to prevent silent data loss. "
            "Check DATABASE_URL, network connectivity, and Supabase status. "
            f"Host: {masked}. Error: {last_exc}"
        )

    logger.info("Database engine created → Other")
    return eng


def get_engine() -> Engine:
    """Return the lazily initialized singleton SQLAlchemy Engine."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                eng = _create_engine()
                SessionLocal.configure(bind=eng)
                _engine = eng
    return _engine


def reset_engine() -> None:
    """Dispose and clear the cached engine (for tests)."""
    global _engine
    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None
        SessionLocal.configure(bind=None)


def __getattr__(name: str) -> Any:
    """Backwards-compatible lazy `from db.database import engine` accessor."""
    if name == "engine":
        return get_engine()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# --------------------------------------------------------------------------- #
# Session factory                                                              #
# --------------------------------------------------------------------------- #

class _LazySessionMaker(sessionmaker):
    """Session factory that binds to get_engine() on first session creation."""

    def __call__(self, **local_kw: Any) -> Session:
        if self.kw.get("bind") is None and "bind" not in local_kw:
            self.configure(bind=get_engine())
        return super().__call__(**local_kw)


SessionLocal: sessionmaker = _LazySessionMaker(
    autocommit=False,        # explicit commits required — safer for our workflows
    autoflush=False,         # flush only on commit or explicit flush()
    expire_on_commit=False,  # keep objects usable after commit
    class_=Session,
)


# --------------------------------------------------------------------------- #
# Table initialisation                                                         #
# --------------------------------------------------------------------------- #

def init_db() -> None:
    """
    Initialise SQLite database tables via Base.metadata.create_all().

    PostgreSQL schemas are managed exclusively by Alembic migrations; calling
    init_db() on PostgreSQL logs and skips create_all().
    """
    eng = get_engine()
    if eng.dialect.name == "sqlite":
        logger.info("Initialising SQLite database tables…")
        Base.metadata.create_all(bind=eng)
        table_names = list(Base.metadata.tables.keys())
        logger.info(f"Tables created / verified: {table_names}")
    else:
        logger.info(
            "PostgreSQL / non-SQLite dialect (%s) detected; skipping create_all (managed by Alembic).",
            eng.dialect.name,
        )


def drop_db() -> None:
    """
    Drop ALL tables managed by this application.

    WARNING: This is destructive — all data will be lost.
    Intended for use in automated tests only.
    """
    logger.warning("Dropping ALL database tables — data will be lost!")
    Base.metadata.drop_all(bind=get_engine())
    logger.info("All tables dropped.")


# --------------------------------------------------------------------------- #
# FastAPI dependency                                                           #
# --------------------------------------------------------------------------- #

def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session and guarantees
    the session is always closed after the request — even on error.
    """
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Context manager helper (for use outside FastAPI)                            #
# --------------------------------------------------------------------------- #

@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """
    Context-manager wrapper around SessionLocal for use in scripts,
    schedulers, and background tasks where FastAPI's Depends is not
    available.
    """
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
        logger.debug("DB transaction committed.")
    except Exception as exc:
        db.rollback()
        logger.error(f"DB transaction rolled back due to: {exc}", exc_info=True)
        raise
    finally:
        db.close()
        logger.debug("DB session closed.")


# --------------------------------------------------------------------------- #
# Health check helper                                                          #
# --------------------------------------------------------------------------- #

def check_db_connection() -> bool:
    """
    Verify that the database is reachable by executing a lightweight
    SELECT 1 query.
    """
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Database health check: OK")
        return True
    except Exception as exc:
        logger.error(f"Database health check failed: {exc}", exc_info=True)
        return False


# --------------------------------------------------------------------------- #
# Retention & Cleanup Helper (24-Hour Permanent Deletion for Rejected Jobs)   #
# --------------------------------------------------------------------------- #

def cleanup_expired_rejected_jobs(db: Optional[Session] = None, max_age_hours: int = 24) -> int:
    """
    Permanently delete user job matches with status 'rejected'
    whose created_at timestamp is older than max_age_hours (default: 24 hours).
    """
    from db.models import UserJobMatch

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=max_age_hours)

    def _execute_cleanup(session: Session) -> int:
        deleted = (
            session.query(UserJobMatch)
            .filter(
                UserJobMatch.status == "rejected",
                UserJobMatch.created_at < cutoff,
            )
            .delete(synchronize_session=False)
        )
        if deleted > 0:
            logger.info(
                f"🧹 Permanently deleted {deleted} rejected match(es) older than {max_age_hours}h (cutoff: {cutoff.isoformat()})."
            )
        return deleted

    if db is not None:
        return _execute_cleanup(db)
    with get_db_context() as session:
        return _execute_cleanup(session)
