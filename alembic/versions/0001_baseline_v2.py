"""v2 baseline schema (jobs and pipeline_runs).

Revision ID: 0001_baseline_v2
Revises:
Create Date: 2026-12-06

Note: On an existing v2 production Supabase database where `jobs` and
`pipeline_runs` already exist, run `alembic stamp 0001_baseline_v2` before
running future upgrades.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_baseline_v2"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the v2 baseline tables (jobs and pipeline_runs)."""
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("company", sa.String(length=255), nullable=False),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("link", sa.String(length=1000), nullable=False),
        sa.Column("apply_url", sa.String(length=1000), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("posted_at", sa.DateTime(), nullable=True),
        sa.Column("scraped_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("match_score", sa.Float(), nullable=True),
        sa.Column("match_reasoning", sa.Text(), nullable=True),
        sa.Column("semantic_score", sa.Float(), nullable=True),
        sa.Column("role_type", sa.String(length=20), nullable=True),
        sa.Column("work_mode", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "source", name="uq_job_id_source"),
    )
    op.create_index(op.f("ix_jobs_job_id"), "jobs", ["job_id"], unique=False)
    op.create_index(op.f("ix_jobs_company"), "jobs", ["company"], unique=False)
    op.create_index(op.f("ix_jobs_source"), "jobs", ["source"], unique=False)
    op.create_index(op.f("ix_jobs_status"), "jobs", ["status"], unique=False)

    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("jobs_found", sa.Integer(), nullable=True),
        sa.Column("jobs_matched", sa.Integer(), nullable=True),
        sa.Column("email_sent", sa.Boolean(), nullable=True),
        sa.Column("whatsapp_sent", sa.Boolean(), nullable=True),
        sa.Column("csv_path", sa.String(length=500), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Drop the v2 baseline tables."""
    op.drop_table("pipeline_runs")
    op.drop_index(op.f("ix_jobs_status"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_source"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_company"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_job_id"), table_name="jobs")
    op.drop_table("jobs")
