"""Alembic migration environment for Autonomous Internship Agent."""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

# Ensure project root is importable
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config.settings import settings  # noqa: E402
from db.database import build_engine_url_and_kwargs  # noqa: E402
from db.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _get_database_url() -> str:
    """Return active DATABASE_URL without going through ConfigParser interpolation."""
    return os.environ.get("DATABASE_URL") or settings.database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    raw_url = _get_database_url()
    normalized_url, _ = build_engine_url_and_kwargs(raw_url, use_nullpool=True)
    context.configure(
        url=normalized_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=normalized_url.startswith("sqlite"),
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    raw_url = _get_database_url()
    normalized_url, engine_kwargs = build_engine_url_and_kwargs(
        raw_url,
        use_nullpool=True,
        debug=settings.debug,
    )
    connectable = create_engine(normalized_url, **engine_kwargs)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=connectable.dialect.name == "sqlite",
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
