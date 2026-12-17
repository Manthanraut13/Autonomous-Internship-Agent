"""PostgreSQL Row Level Security (RLS) cross-user isolation tests.

Runs against `TEST_POSTGRES_URL` (e.g., CI Postgres container with
`tests/fixtures/postgres_supabase_shim.sql` applied).
"""

from __future__ import annotations

import json
import os
import sys
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL not set (runs in Postgres CI job)",
)


def test_rls_isolates_user_a_from_user_b():
    eng = create_engine(POSTGRES_URL)
    shim_path = os.path.join(
        os.path.dirname(__file__), "fixtures", "postgres_supabase_shim.sql"
    )
    with open(shim_path, "r", encoding="utf-8") as fh:
        shim_sql = fh.read()

    with eng.begin() as conn:
        conn.execute(text(shim_sql))

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", POSTGRES_URL)
    command.upgrade(cfg, "head")

    user_a = uuid.uuid4()
    user_b = uuid.uuid4()

    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, email, role, status, onboarding_step, created_at) VALUES (:id, :em, 'user', 'active', 0, now())"),
            [{"id": str(user_a), "em": f"{user_a}@example.com"}, {"id": str(user_b), "em": f"{user_b}@example.com"}],
        )
        conn.execute(
            text("INSERT INTO user_profiles (user_id, skills, education, experience, experience_level, updated_at) VALUES (:uid, '[]'::json, '[]'::json, '[]'::json, 'intern', now())"),
            [{"uid": str(user_a)}, {"uid": str(user_b)}],
        )
        conn.execute(
            text("INSERT INTO user_api_keys (id, user_id, provider, encrypted_key, last4) VALUES (:id, :uid, 'groq', 'gAAAAABsecret', '1234')"),
            [{"id": str(uuid.uuid4()), "uid": str(user_b)}],
        )

    # Query as User A under `authenticated` role
    with eng.begin() as conn:
        conn.execute(text("SET LOCAL ROLE authenticated"))
        conn.execute(
            text("SELECT set_config('request.jwt.claims', :claims, true)"),
            {"claims": json.dumps({"sub": str(user_a)})},
        )
        profiles = conn.execute(text("SELECT user_id FROM user_profiles")).fetchall()
        assert len(profiles) == 1
        assert str(profiles[0][0]) == str(user_a)

        # User A cannot read User B's encrypted API key
        keys = conn.execute(text("SELECT id FROM user_api_keys")).fetchall()
        assert len(keys) == 0

    eng.dispose()
