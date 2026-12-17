"""Multi-user v3 schema (16 tables, indexes, and initial source registry).

Revision ID: 0002_multi_user_schema
Revises: 0001_baseline_v2
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_multi_user_schema"
down_revision: Union[str, Sequence[str], None] = "0001_baseline_v2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _use_pgvector() -> bool:
    try:
        from config.settings import settings

        return bool(getattr(settings, "use_pgvector", False))
    except Exception:
        return False


def _embedding_sa_type(dialect_name: str):
    if dialect_name == "postgresql" and _use_pgvector():
        from pgvector.sqlalchemy import Vector  # type: ignore

        return Vector(384)
    return sa.JSON()


def upgrade() -> None:
    """Rename v2 legacy tables if present and create all 16 v3 tables."""
    bind = op.get_bind()
    dialect_name = bind.dialect.name
    existing_tables: set[str] = set()
    if not context.is_offline_mode():
        inspector = sa.inspect(bind)
        existing_tables = set(inspector.get_table_names())

        if dialect_name == "postgresql" and _use_pgvector():
            op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))

        # Preserve v2 tables for §12.2 migration before creating v3 tables
        if "jobs" in existing_tables:
            job_cols = {c["name"] for c in inspector.get_columns("jobs")}
            if "dedupe_key" not in job_cols and "jobs_v2_legacy" not in existing_tables:
                op.rename_table("jobs", "jobs_v2_legacy")

        if "pipeline_runs" in existing_tables:
            run_cols = {c["name"] for c in inspector.get_columns("pipeline_runs")}
            if "trigger" not in run_cols and "pipeline_runs_v2_legacy" not in existing_tables:
                op.rename_table("pipeline_runs", "pipeline_runs_v2_legacy")
    elif dialect_name == "postgresql" and _use_pgvector():
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))

    emb_type = _embedding_sa_type(dialect_name)

    # 1. users (invite_id FK added after invite_codes on PostgreSQL)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="user"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("invite_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("onboarding_step", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("privacy_accepted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 2. invite_codes
    op.create_table(
        "invite_codes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True, server_default="1"),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_invite_codes_code"),
    )
    op.create_index("ix_invite_codes_code", "invite_codes", ["code"], unique=True)

    if dialect_name != "sqlite":
        op.create_foreign_key(
            "fk_users_invite_id",
            "users",
            "invite_codes",
            ["invite_id"],
            ["id"],
            ondelete="SET NULL",
        )

    # 3. user_profiles
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("resume_text", sa.Text(), nullable=True),
        sa.Column("resume_hash", sa.String(length=64), nullable=True),
        sa.Column("headline", sa.String(length=255), nullable=True),
        sa.Column("skills", sa.JSON(), nullable=False),
        sa.Column("education", sa.JSON(), nullable=False),
        sa.Column("experience", sa.JSON(), nullable=False),
        sa.Column("experience_level", sa.String(length=20), nullable=False, server_default="intern"),
        sa.Column("profile_digest", sa.Text(), nullable=True),
        sa.Column("profile_embedding", emb_type, nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )

    # 4. user_preferences
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_types", sa.JSON(), nullable=False),
        sa.Column("target_roles", sa.JSON(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("include_keywords", sa.JSON(), nullable=False),
        sa.Column("exclude_keywords", sa.JSON(), nullable=False),
        sa.Column("exclude_companies", sa.JSON(), nullable=False),
        sa.Column("locations", sa.JSON(), nullable=False),
        sa.Column("remote_mode", sa.String(length=30), nullable=False, server_default="any"),
        sa.Column("min_stipend", sa.Integer(), nullable=True),
        sa.Column("max_age_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("min_quick_score", sa.Float(), nullable=False, server_default="40.0"),
        sa.Column("enabled_sources", sa.JSON(), nullable=False),
        sa.Column("watchlist_company_ids", sa.JSON(), nullable=False),
        sa.Column("muted_company_ids", sa.JSON(), nullable=False),
        sa.Column("digest_mode", sa.String(length=20), nullable=False, server_default="both"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )

    # 5. sources
    sources_table = op.create_table(
        "sources",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("globally_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="healthy"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("avg_yield", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )

    # 6. companies
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=True),
        sa.Column("careers_url", sa.String(length=1000), nullable=True),
        sa.Column("ats_type", sa.String(length=40), nullable=True),
        sa.Column("ats_slug", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("added_by", sa.String(length=20), nullable=False, server_default="admin"),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_job_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_companies_domain", "companies", ["domain"], unique=False)

    # 7. jobs
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dedupe_key", sa.String(length=255), nullable=False),
        sa.Column("canonical_url", sa.String(length=1000), nullable=False),
        sa.Column("apply_url", sa.String(length=1000), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("company", sa.String(length=255), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column("remote_flag", sa.Boolean(), nullable=True),
        sa.Column("job_type", sa.String(length=40), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_key"], ["sources.key"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_jobs_dedupe_key", "jobs", ["dedupe_key"], unique=True)
    op.create_index("ix_jobs_last_seen_at", "jobs", ["last_seen_at"], unique=False)

    # 8. job_facts
    op.create_table(
        "job_facts",
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("required_skills", sa.JSON(), nullable=False),
        sa.Column("seniority", sa.String(length=30), nullable=True),
        sa.Column("domain", sa.String(length=100), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("embedding", emb_type, nullable=True),
        sa.Column("extracted_by", sa.String(length=40), nullable=False, server_default="rules"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id"),
    )

    # 9. user_job_matches
    op.create_table(
        "user_job_matches",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quick_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("ai_score", sa.Float(), nullable=True),
        sa.Column("ai_reasoning", sa.Text(), nullable=True),
        sa.Column("key_matches", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="new"),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.Column("notified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_user_job_match"),
    )
    op.create_index(
        "ix_user_job_matches_user_status_created",
        "user_job_matches",
        ["user_id", "status", "created_at"],
        unique=False,
    )

    # 10. llm_usage
    op.create_table(
        "llm_usage",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("key_source", sa.String(length=20), nullable=False, server_default="shared"),
        sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_llm_usage_date_user", "llm_usage", ["date", "user_id"], unique=False)

    # 11. user_api_keys
    op.create_table(
        "user_api_keys",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=30), nullable=False, server_default="groq"),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("last4", sa.String(length=4), nullable=False),
        sa.Column("validated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "provider", name="uq_user_api_key_provider"),
    )

    # 12. pipeline_runs
    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False, server_default="cron"),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="running"),
        sa.Column("stage", sa.String(length=30), nullable=True),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.Column("gh_run_url", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    # 13. pipeline_events
    op.create_table(
        "pipeline_events",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False, server_default="INFO"),
        sa.Column("stage", sa.String(length=30), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("platform", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pipeline_events_run_ts", "pipeline_events", ["run_id", "ts"], unique=False)

    # 14. notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False, server_default="in_app"),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.Column("clicked_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="sent"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_notifications_idempotency_key"),
    )

    # 15. audit_log
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target", sa.String(length=255), nullable=True),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    # 16. company_suggestions
    op.create_table(
        "company_suggestions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name_or_url", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("detected_company_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["detected_company_id"], ["companies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    # Seed initial source registry + archived legacy_v2 source
    op.bulk_insert(
        sources_table,
        [
            {"key": "ats_greenhouse", "display_name": "Greenhouse ATS", "kind": "ats_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Public Greenhouse boards API"},
            {"key": "ats_lever", "display_name": "Lever ATS", "kind": "ats_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Public Lever postings API"},
            {"key": "ats_ashby", "display_name": "Ashby ATS", "kind": "ats_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Public Ashby job board API"},
            {"key": "ats_smartrecruiters", "display_name": "SmartRecruiters ATS", "kind": "ats_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Public SmartRecruiters postings API"},
            {"key": "ats_recruitee", "display_name": "Recruitee ATS", "kind": "ats_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Public Recruitee offers API"},
            {"key": "jsonld_careers", "display_name": "Company Career Pages (JSON-LD)", "kind": "jsonld", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Schema.org JobPosting extractor"},
            {"key": "adzuna", "display_name": "Adzuna Jobs API", "kind": "aggregator_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Official Adzuna developer API"},
            {"key": "remotive", "display_name": "Remotive", "kind": "aggregator_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Official Remotive public API"},
            {"key": "himalayas", "display_name": "Himalayas", "kind": "aggregator_api", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Official Himalayas public API"},
            {"key": "curated_feeds", "display_name": "Curated Community Feeds", "kind": "feed", "globally_enabled": True, "status": "healthy", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Open curated internship repositories"},
            {"key": "legacy_v2", "display_name": "Legacy v2 Archive", "kind": "feed", "globally_enabled": False, "status": "down", "consecutive_failures": 0, "avg_yield": 0.0, "notes": "Archived source for v2->v3 migrated rows"},
        ],
    )


def downgrade() -> None:
    """Drop v3 tables and restore v2 legacy tables if they were renamed."""
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    op.drop_table("company_suggestions")
    op.drop_table("audit_log")
    op.drop_table("notifications")
    op.drop_index("ix_pipeline_events_run_ts", table_name="pipeline_events")
    op.drop_table("pipeline_events")
    op.drop_table("pipeline_runs")
    op.drop_table("user_api_keys")
    op.drop_index("ix_llm_usage_date_user", table_name="llm_usage")
    op.drop_table("llm_usage")
    op.drop_index("ix_user_job_matches_user_status_created", table_name="user_job_matches")
    op.drop_table("user_job_matches")
    op.drop_table("job_facts")
    op.drop_index("ix_jobs_last_seen_at", table_name="jobs")
    op.drop_index("ix_jobs_dedupe_key", table_name="jobs")
    op.drop_table("jobs")
    op.drop_index("ix_companies_domain", table_name="companies")
    op.drop_table("companies")
    op.drop_table("sources")
    op.drop_table("user_preferences")
    op.drop_table("user_profiles")

    if dialect_name != "sqlite":
        op.drop_constraint("fk_users_invite_id", "users", type_="foreignkey")

    op.drop_index("ix_invite_codes_code", table_name="invite_codes")
    op.drop_table("invite_codes")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

    if not context.is_offline_mode():
        inspector = sa.inspect(bind)
        existing_tables = set(inspector.get_table_names())
        if "jobs_v2_legacy" in existing_tables and "jobs" not in existing_tables:
            op.rename_table("jobs_v2_legacy", "jobs")
        if "pipeline_runs_v2_legacy" in existing_tables and "pipeline_runs" not in existing_tables:
            op.rename_table("pipeline_runs_v2_legacy", "pipeline_runs")
