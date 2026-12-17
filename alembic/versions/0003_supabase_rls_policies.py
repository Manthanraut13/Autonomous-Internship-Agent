"""Enable Supabase Row Level Security (RLS) policies on all 16 v3 tables.

Revision ID: 0003_supabase_rls_policies
Revises: 0002_multi_user_schema
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003_supabase_rls_policies"
down_revision: Union[str, Sequence[str], None] = "0002_multi_user_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ALL_TABLES = [
    "users",
    "invite_codes",
    "user_profiles",
    "user_preferences",
    "sources",
    "companies",
    "jobs",
    "job_facts",
    "user_job_matches",
    "llm_usage",
    "user_api_keys",
    "pipeline_runs",
    "pipeline_events",
    "notifications",
    "audit_log",
    "company_suggestions",
]

USER_OWNED_ALL_TABLES = [
    "user_profiles",
    "user_preferences",
    "user_job_matches",
    "notifications",
    "company_suggestions",
]

SHARED_READ_TABLES = [
    "sources",
    "companies",
    "jobs",
    "job_facts",
]


def upgrade() -> None:
    """Enable RLS and create least-privilege policies on PostgreSQL."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in ALL_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))

    # User-owned tables: full self-access for authenticated users
    for table in USER_OWNED_ALL_TABLES:
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_self_all ON {table} "
                f"FOR ALL TO authenticated "
                f"USING (auth.uid() = user_id) "
                f"WITH CHECK (auth.uid() = user_id)"
            )
        )

    # user_api_keys: authenticated users may write/delete their own key, but never SELECT encrypted_key
    for action in ("INSERT", "UPDATE", "DELETE"):
        if action == "INSERT":
            op.execute(
                sa.text(
                    "CREATE POLICY user_api_keys_self_insert ON user_api_keys "
                    "FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id)"
                )
            )
        elif action == "UPDATE":
            op.execute(
                sa.text(
                    "CREATE POLICY user_api_keys_self_update ON user_api_keys "
                    "FOR UPDATE TO authenticated "
                    "USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id)"
                )
            )
        else:
            op.execute(
                sa.text(
                    "CREATE POLICY user_api_keys_self_delete ON user_api_keys "
                    "FOR DELETE TO authenticated USING (auth.uid() = user_id)"
                )
            )

    # users: self select & update only
    op.execute(
        sa.text(
            "CREATE POLICY users_self_select ON users "
            "FOR SELECT TO authenticated USING (auth.uid() = id)"
        )
    )
    op.execute(
        sa.text(
            "CREATE POLICY users_self_update ON users "
            "FOR UPDATE TO authenticated "
            "USING (auth.uid() = id) WITH CHECK (auth.uid() = id)"
        )
    )

    # llm_usage: users see only their own rows; system (user_id IS NULL) rows are service-role only
    op.execute(
        sa.text(
            "CREATE POLICY llm_usage_self_select ON llm_usage "
            "FOR SELECT TO authenticated USING (auth.uid() = user_id)"
        )
    )

    # Shared read-only tables for authenticated users (writes via service role)
    for table in SHARED_READ_TABLES:
        op.execute(
            sa.text(
                f"CREATE POLICY {table}_authenticated_select ON {table} "
                f"FOR SELECT TO authenticated USING (true)"
            )
        )


def downgrade() -> None:
    """Drop RLS policies and disable RLS on PostgreSQL."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in SHARED_READ_TABLES:
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_authenticated_select ON {table}"))

    op.execute(sa.text("DROP POLICY IF EXISTS llm_usage_self_select ON llm_usage"))
    op.execute(sa.text("DROP POLICY IF EXISTS users_self_update ON users"))
    op.execute(sa.text("DROP POLICY IF EXISTS users_self_select ON users"))
    op.execute(sa.text("DROP POLICY IF EXISTS user_api_keys_self_delete ON user_api_keys"))
    op.execute(sa.text("DROP POLICY IF EXISTS user_api_keys_self_update ON user_api_keys"))
    op.execute(sa.text("DROP POLICY IF EXISTS user_api_keys_self_insert ON user_api_keys"))

    for table in USER_OWNED_ALL_TABLES:
        op.execute(sa.text(f"DROP POLICY IF EXISTS {table}_self_all ON {table}"))

    for table in ALL_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
