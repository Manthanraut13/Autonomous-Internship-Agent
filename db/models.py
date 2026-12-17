"""
db/models.py
------------
SQLAlchemy 2.0 ORM models for the Autonomous Internship Agent (v3 Multi-User).

Defines all 16 multi-user tables:
    User, InviteCode, UserProfile, UserPreference, Source, Company, Job,
    JobFact, UserJobMatch, LlmUsage, UserApiKey, PipelineRun, PipelineEvent,
    Notification, AuditLog, CompanySuggestion.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase


def _utcnow() -> datetime:
    """Naive UTC now for DateTime columns (replaces deprecated datetime.utcnow)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _embedding_type():
    """Return Vector(384) (with JSON(none_as_null=True) variant on SQLite) when USE_PGVECTOR=true, else JSON(none_as_null=True)."""
    try:
        from config.settings import settings

        if getattr(settings, "use_pgvector", False):
            from pgvector.sqlalchemy import Vector  # type: ignore

            return Vector(384).with_variant(JSON(none_as_null=True), "sqlite")
    except Exception:
        pass
    return JSON(none_as_null=True)


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.0 declarative base."""

    __allow_unmapped__ = True


# =========================================================================== #
# 1. Users & Invites                                                          #
# =========================================================================== #


class User(Base):
    """Application user account linked 1:1 with Supabase auth.users.id."""

    __tablename__ = "users"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=True)
    role = Column(String(20), nullable=False, default="user")  # 'user' | 'admin'
    status = Column(
        String(20), nullable=False, default="pending"
    )  # 'pending' | 'active' | 'paused' | 'banned'
    invite_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("invite_codes.id", ondelete="SET NULL", use_alter=True, name="fk_users_invite_id"),
        nullable=True,
    )
    onboarding_step = Column(Integer, nullable=False, default=0)
    privacy_accepted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    last_seen_at = Column(DateTime, nullable=True)

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}', role='{self.role}', status='{self.status}')>"


class InviteCode(Base):
    """Admin-issued invite codes gating beta access."""

    __tablename__ = "invite_codes"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(64), unique=True, nullable=False, index=True)
    created_by = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    max_uses = Column(Integer, nullable=True, default=1)
    used_count = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime, nullable=True)
    note = Column(String(255), nullable=True)
    revoked = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<InviteCode(code='{self.code}', used={self.used_count}/{self.max_uses}, revoked={self.revoked})>"


# =========================================================================== #
# 2. User Profiles & Preferences                                              #
# =========================================================================== #


class UserProfile(Base):
    """Structured resume profile (PII-stripped digest + optional embedding)."""

    __tablename__ = "user_profiles"

    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    resume_text = Column(Text, nullable=True)
    resume_hash = Column(String(64), nullable=True)
    headline = Column(String(255), nullable=True)
    skills = Column(JSON, nullable=False, default=list)
    education = Column(JSON, nullable=False, default=list)
    experience = Column(JSON, nullable=False, default=list)
    experience_level = Column(
        String(20), nullable=False, default="intern"
    )  # 'intern' | 'entry' | 'mid' | 'senior'
    profile_digest = Column(Text, nullable=True)
    profile_embedding = Column(_embedding_type(), nullable=True)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)


class UserPreference(Base):
    """Per-user job search, source, watchlist, and digest preferences."""

    __tablename__ = "user_preferences"

    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    job_types = Column(JSON, nullable=False, default=list)
    target_roles = Column(JSON, nullable=False, default=list)
    fields = Column(JSON, nullable=False, default=list)
    include_keywords = Column(JSON, nullable=False, default=list)
    exclude_keywords = Column(JSON, nullable=False, default=list)
    exclude_companies = Column(JSON, nullable=False, default=list)
    locations = Column(JSON, nullable=False, default=list)
    remote_mode = Column(String(30), nullable=False, default="any")
    min_stipend = Column(Integer, nullable=True)
    max_age_days = Column(Integer, nullable=False, default=7)
    min_quick_score = Column(Float, nullable=False, default=40.0)
    enabled_sources = Column(JSON, nullable=False, default=list)
    watchlist_company_ids = Column(JSON, nullable=False, default=list)
    muted_company_ids = Column(JSON, nullable=False, default=list)
    digest_mode = Column(
        String(20), nullable=False, default="both"
    )  # 'morning' | 'evening' | 'both' | 'off'
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)


# =========================================================================== #
# 3. Sources, Companies & Shared Job Pool                                     #
# =========================================================================== #


class Source(Base):
    """Registry of ingestion adapters and their circuit-breaker health."""

    __tablename__ = "sources"

    key = Column(String(64), primary_key=True)
    display_name = Column(String(120), nullable=False)
    kind = Column(
        String(30), nullable=False
    )  # 'ats_api' | 'jsonld' | 'aggregator_api' | 'feed'
    globally_enabled = Column(Boolean, nullable=False, default=True)
    status = Column(
        String(20), nullable=False, default="healthy"
    )  # 'healthy' | 'degraded' | 'down'
    consecutive_failures = Column(Integer, nullable=False, default=0)
    last_success_at = Column(DateTime, nullable=True)
    avg_yield = Column(Float, nullable=False, default=0.0)
    notes = Column(Text, nullable=True)


class Company(Base):
    """Verified company career-page / ATS registry."""

    __tablename__ = "companies"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    domain = Column(String(255), nullable=True, index=True)
    careers_url = Column(String(1000), nullable=True)
    ats_type = Column(String(40), nullable=True)
    ats_slug = Column(String(255), nullable=True)
    status = Column(
        String(20), nullable=False, default="pending"
    )  # 'pending' | 'verified' | 'broken' | 'unsupported' | 'rejected'
    added_by = Column(String(20), nullable=False, default="admin")  # 'admin' | 'user' | 'feed'
    tags = Column(JSON, nullable=False, default=list)
    last_checked_at = Column(DateTime, nullable=True)
    last_job_count = Column(Integer, nullable=False, default=0)
    consecutive_failures = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_utcnow, nullable=False)


class Job(Base):
    """Deduplicated shared job pool across all users."""

    __tablename__ = "jobs"

    __table_args__ = (
        Index("ix_jobs_dedupe_key", "dedupe_key", unique=True),
        Index("ix_jobs_last_seen_at", "last_seen_at"),
    )

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dedupe_key = Column(String(255), nullable=False)
    canonical_url = Column(String(1000), nullable=False)
    apply_url = Column(String(1000), nullable=True)
    title = Column(String(255), nullable=False)
    company = Column(String(255), nullable=False)
    company_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
    )
    location = Column(String(255), nullable=True)
    remote_flag = Column(Boolean, nullable=True)
    job_type = Column(String(40), nullable=True)
    description = Column(Text, nullable=True)
    posted_at = Column(DateTime, nullable=True)
    first_seen_at = Column(DateTime, default=_utcnow, nullable=False)
    last_seen_at = Column(DateTime, default=_utcnow, nullable=False)
    source_key = Column(
        String(64),
        ForeignKey("sources.key", ondelete="RESTRICT"),
        nullable=False,
    )
    sources = Column(JSON, nullable=False, default=list)


class JobFact(Base):
    """Extracted structured metadata & dense embedding computed once per job."""

    __tablename__ = "job_facts"

    job_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    required_skills = Column(JSON, nullable=False, default=list)
    seniority = Column(String(30), nullable=True)
    domain = Column(String(100), nullable=True)
    summary = Column(Text, nullable=True)
    embedding = Column(_embedding_type(), nullable=True)
    extracted_by = Column(String(40), nullable=False, default="rules")
    created_at = Column(DateTime, default=_utcnow, nullable=False)


# =========================================================================== #
# 4. Per-User Matches, LLM Usage & Encrypted BYO Keys                         #
# =========================================================================== #


class UserJobMatch(Base):
    """Per-user scored job match and application-tracker lifecycle."""

    __tablename__ = "user_job_matches"

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_user_job_match"),
        Index(
            "ix_user_job_matches_user_status_created",
            "user_id",
            "status",
            "created_at",
        ),
    )

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    quick_score = Column(Float, nullable=False, default=0.0)
    ai_score = Column(Float, nullable=True)
    ai_reasoning = Column(Text, nullable=True)
    key_matches = Column(JSON, nullable=False, default=list)
    status = Column(
        String(20), nullable=False, default="new"
    )  # 'new' | 'saved' | 'applied' | 'interviewing' | 'offer' | 'rejected' | 'archived'
    seen_at = Column(DateTime, nullable=True)
    notified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)


class LlmUsage(Base):
    """Daily token and call accounting (IST day) for shared & BYO Groq keys."""

    __tablename__ = "llm_usage"

    __table_args__ = (
        Index("ix_llm_usage_date_user", "date", "user_id"),
    )

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    date = Column(Date, nullable=False)
    model = Column(String(120), nullable=False)
    key_source = Column(String(20), nullable=False, default="shared")  # 'shared' | 'user'
    calls = Column(Integer, nullable=False, default=0)
    tokens_in = Column(Integer, nullable=False, default=0)
    tokens_out = Column(Integer, nullable=False, default=0)


class UserApiKey(Base):
    """Fernet-encrypted per-user BYO API keys (never returned in API responses)."""

    __tablename__ = "user_api_keys"

    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_user_api_key_provider"),
    )

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider = Column(String(30), nullable=False, default="groq")
    encrypted_key = Column(Text, nullable=False)
    last4 = Column(String(4), nullable=False)
    validated_at = Column(DateTime, nullable=True)


# =========================================================================== #
# 5. Pipeline Telemetry, Notifications, Audit & Company Suggestions           #
# =========================================================================== #


class PipelineRun(Base):
    """Execution record for each scheduled or manual 5-stage pipeline run."""

    __tablename__ = "pipeline_runs"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    trigger = Column(String(20), nullable=False, default="cron")  # 'cron' | 'manual'
    started_at = Column(DateTime, default=_utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(
        String(20), nullable=False, default="running"
    )  # 'running' | 'completed' | 'partial' | 'failed'
    stage = Column(String(30), nullable=True)
    stats = Column(JSON, nullable=False, default=dict)
    gh_run_url = Column(String(500), nullable=True)


class PipelineEvent(Base):
    """Structured stage log events streamed to the admin run viewer."""

    __tablename__ = "pipeline_events"

    __table_args__ = (
        Index("ix_pipeline_events_run_ts", "run_id", "ts"),
    )

    id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    run_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    ts = Column(DateTime, default=_utcnow, nullable=False)
    level = Column(String(20), nullable=False, default="INFO")
    stage = Column(String(30), nullable=True)
    message = Column(Text, nullable=False)
    platform = Column(String(64), nullable=True)


class Notification(Base):
    """Idempotent email & in-app notifications with digest click-through tracking."""

    __tablename__ = "notifications"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("pipeline_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    type = Column(String(50), nullable=False)
    channel = Column(String(20), nullable=False, default="in_app")  # 'email' | 'in_app'
    payload = Column(JSON, nullable=False, default=dict)
    idempotency_key = Column(String(255), unique=True, nullable=False)
    sent_at = Column(DateTime, default=_utcnow, nullable=False)
    read_at = Column(DateTime, nullable=True)
    clicked_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default="sent")
    error = Column(Text, nullable=True)


class AuditLog(Base):
    """Immutable log of security and admin actions."""

    __tablename__ = "audit_log"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action = Column(String(100), nullable=False)
    target = Column(String(255), nullable=True)
    ts = Column(DateTime, default=_utcnow, nullable=False)
    meta = Column(JSON, nullable=False, default=dict)


class CompanySuggestion(Base):
    """User-submitted company career pages pending auto-detection or admin review."""

    __tablename__ = "company_suggestions"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name_or_url = Column(String(500), nullable=False)
    status = Column(
        String(20), nullable=False, default="open"
    )  # 'open' | 'approved' | 'rejected' | 'duplicate'
    detected_company_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_by = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=_utcnow, nullable=False)
