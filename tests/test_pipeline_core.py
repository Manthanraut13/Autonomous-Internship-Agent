"""End-to-end tests for the decoupled 5-stage v3 pipeline (`INGEST -> ENRICH -> MATCH -> REVIEW -> NOTIFY -> RETENTION`)."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.models import Base, Company, Job, JobFact, Notification, PipelineEvent, PipelineRun, Source, User, UserJobMatch, UserPreference, UserProfile
from pipeline.enrich import run_enrich
from pipeline.ingest import run_ingest, upsert_job
from pipeline.match import run_match
from pipeline.notify import run_notify
from pipeline.query_planner import build_ingest_plan
from pipeline.retention import run_retention
from pipeline.review import run_review
from pipeline.run_manager import WallClockBudget, start_run
from sources.base import FetchResult, RawJob, SourceAdapter
from sources.registry import get_adapter, register_adapter


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        db.add(Source(key="remotive", display_name="Remotive", kind="aggregator_api", globally_enabled=True, status="healthy"))
        db.add(Source(key="ats_greenhouse", display_name="Greenhouse", kind="ats_api", globally_enabled=True, status="healthy"))
        db.add(Source(key="down_src", display_name="Down", kind="feed", globally_enabled=True, status="down"))
        db.commit()
        yield db
    engine.dispose()


def test_query_planner_round_robin_and_watchlist_priority(db_session):
    u1, u2 = uuid.uuid4(), uuid.uuid4()
    db_session.add(User(id=u1, email="u1@example.com", status="active"))
    db_session.add(User(id=u2, email="u2@example.com", status="active"))
    c_normal = Company(id=uuid.uuid4(), name="NormalCo", status="verified", ats_type="greenhouse", ats_slug="normal")
    c_watch = Company(id=uuid.uuid4(), name="WatchCo", status="verified", ats_type="greenhouse", ats_slug="watch")
    db_session.add_all([c_normal, c_watch])
    db_session.add(UserPreference(user_id=u1, target_roles=["AI Intern", "ML Intern"], fields=[], include_keywords=[], exclude_keywords=[], exclude_companies=[], locations=[], job_types=[], enabled_sources=[], watchlist_company_ids=[str(c_watch.id)], muted_company_ids=[]))
    db_session.add(UserPreference(user_id=u2, target_roles=["Product Intern", "Figma"], fields=[], include_keywords=[], exclude_keywords=[], exclude_companies=[], locations=[], job_types=[], enabled_sources=[], watchlist_company_ids=[], muted_company_ids=[]))
    db_session.commit()

    plan = build_ingest_plan(db_session)
    assert "down_src" not in plan.queries_by_source
    assert "down_src" in plan.skipped_sources
    # Round-robin: u1[0], u2[0], u1[1], u2[1]
    assert plan.queries_by_source["remotive"][:4] == ["AI Intern", "Product Intern", "ML Intern", "Figma"]
    # Watchlisted company appears first
    assert plan.companies[0]["name"] == "WatchCo"


def test_ingest_dedupe_prefers_direct_ats_and_filter_before_store(db_session):
    run = start_run(db_session, trigger="manual")
    agg_job = RawJob(
        title="Software Engineering Intern",
        company="Acme",
        canonical_url="https://example.com/jobs/1",
        apply_url="https://aggregator.example/apply/1",
        source_key="remotive",
        description="Build Python services and APIs.",
        is_direct_ats=False,
    )
    ats_job = RawJob(
        title="Software Engineering Intern",
        company="Acme",
        canonical_url="https://boards.greenhouse.io/acme/jobs/1",
        apply_url="https://boards.greenhouse.io/acme/jobs/1",
        source_key="ats_greenhouse",
        description="Build Python services and APIs.",
        is_direct_ats=True,
        dedupe_key=agg_job.compute_dedupe_key(),
    )
    senior_job = RawJob(
        title="Director of Engineering",
        company="Acme",
        canonical_url="https://example.com/jobs/2",
        source_key="remotive",
    )

    class _FakeAdapter(SourceAdapter):
        def __init__(self, key, jobs):
            self.key = key
            self.kind = "aggregator_api"
            self._jobs = jobs

        def fetch(self, queries, companies, **kwargs):
            return FetchResult(jobs=self._jobs, fetched_count=len(self._jobs))

    orig_rem = get_adapter("remotive")
    orig_gh = get_adapter("ats_greenhouse")
    try:
        register_adapter(_FakeAdapter("remotive", [agg_job, senior_job]))
        register_adapter(_FakeAdapter("ats_greenhouse", [ats_job]))
        stats = run_ingest(db_session, run.id)
    finally:
        if orig_rem:
            register_adapter(orig_rem)
        if orig_gh:
            register_adapter(orig_gh)

    assert stats["dropped"] == 1
    assert stats["inserted"] == 1
    stored = db_session.query(Job).one()
    assert stored.apply_url == "https://boards.greenhouse.io/acme/jobs/1"
    assert sorted(stored.sources) == ["ats_greenhouse", "remotive"]


def test_enrich_match_notify_idempotency_and_retention(db_session):
    u1 = uuid.uuid4()
    db_session.add(User(id=u1, email="design@example.com", status="active"))
    db_session.add(
        UserProfile(
            user_id=u1,
            headline="Product Design Student",
            skills=["Figma", "UI/UX", "Prototyping"],
            education=[],
            experience=[],
            experience_level="intern",
            profile_digest="Level: intern\nSkills: Figma, UI/UX, Prototyping",
        )
    )
    db_session.add(
        UserPreference(
            user_id=u1,
            job_types=["internship"],
            target_roles=["Design Intern"],
            fields=["Design"],
            include_keywords=[],
            exclude_keywords=[],
            exclude_companies=[],
            locations=[],
            remote_mode="any",
            max_age_days=7,
            min_quick_score=10.0,
            enabled_sources=[],
            watchlist_company_ids=[],
            muted_company_ids=[],
            digest_mode="both",
        )
    )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    j_fresh = Job(
        id=uuid.uuid4(),
        dedupe_key="fresh-1",
        canonical_url="https://example.com/design-intern",
        apply_url="https://example.com/design-intern",
        title="Product Design Intern",
        company="FigmaCo",
        remote_flag=True,
        job_type="internship",
        description="Work with Figma, UI/UX, and Prototyping on our design system.",
        posted_at=now,
        first_seen_at=now,
        last_seen_at=now,
        source_key="remotive",
        sources=["remotive"],
    )
    j_old_saved = Job(
        id=uuid.uuid4(),
        dedupe_key="old-saved",
        canonical_url="https://example.com/old-saved",
        title="Old Saved Intern",
        company="SaveCo",
        first_seen_at=now - timedelta(days=45),
        last_seen_at=now - timedelta(days=45),
        source_key="remotive",
        sources=["remotive"],
    )
    j_old_unmatched = Job(
        id=uuid.uuid4(),
        dedupe_key="old-drop",
        canonical_url="https://example.com/old-drop",
        title="Old Unmatched Intern",
        company="DropCo",
        first_seen_at=now - timedelta(days=45),
        last_seen_at=now - timedelta(days=45),
        source_key="remotive",
        sources=["remotive"],
    )
    db_session.add_all([j_fresh, j_old_saved, j_old_unmatched])
    db_session.flush()
    db_session.add(UserJobMatch(id=uuid.uuid4(), user_id=u1, job_id=j_old_saved.id, quick_score=80.0, status="saved"))
    db_session.commit()

    run = start_run(db_session, trigger="manual")
    e1 = run_enrich(db_session, run.id)
    assert e1["jobs_enriched"] == 3
    assert e1["profiles_enriched"] == 1

    # Second enrich skips already-enriched rows
    e2 = run_enrich(db_session, run.id)
    assert e2["jobs_enriched"] == 0
    assert e2["profiles_enriched"] == 0

    m_stats = run_match(db_session, run.id)
    assert m_stats["matches_upserted"] >= 1

    # Notify idempotency (in_app + email digest)
    n1 = run_notify(db_session, run.id)
    n2 = run_notify(db_session, run.id)
    assert n1["notifications_created"] == 2
    assert n2["notifications_created"] == 0
    assert db_session.query(Notification).count() == 2

    # Retention keeps saved old job, deletes unmatched old job
    ret = run_retention(db_session, job_days=30)
    assert ret["jobs_deleted"] == 1
    remaining_keys = {j.dedupe_key for j in db_session.query(Job).all()}
    assert "old-saved" in remaining_keys
    assert "old-drop" not in remaining_keys
