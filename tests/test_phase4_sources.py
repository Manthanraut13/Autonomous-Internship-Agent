"""
tests/test_phase4_sources.py
----------------------------
Offline fixture-based tests for Phase 4 company-first sources, polite HTTP
client, ATS detector, circuit breakers, CSV importer, and suggest endpoint.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Dict

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth.dependencies import get_current_user
from db.database import Base, get_db
from db.models import Company, PipelineRun, Source, User
from main import app
from pipeline.ingest import run_ingest
from scripts.import_companies import import_companies_csv
from sources.aggregators import AdzunaAdapter, HimalayasAdapter, RemotiveAdapter
from sources.ats_adapters import (
    AshbyAdapter,
    GreenhouseAdapter,
    LeverAdapter,
    RecruiteeAdapter,
    SmartRecruitersAdapter,
)
from sources.base import FetchResult, SourceAdapter
from sources.curated_feeds import CuratedFeedsAdapter
from sources.detector import detect_company_ats, probe_ats_endpoint
from sources.health import probe_down_sources, record_company_outcome, record_source_outcome
from sources.http_client import PoliteHttpClient
from sources.jsonld_adapter import JsonLdCareersAdapter
from sources.registry import get_adapter, register_adapter


def _make_client(handler) -> PoliteHttpClient:
    transport = httpx.MockTransport(handler)
    return PoliteHttpClient(
        min_interval_per_host=0.0,
        max_retries=2,
        backoff_base=0.0,
        client_factory=lambda: httpx.Client(transport=transport),
        sleep_fn=lambda _: None,
    )


def _setup_sqlite():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def _seed_sources(db):
    rows = [
        ("ats_greenhouse", "Greenhouse ATS", "ats_api"),
        ("ats_lever", "Lever ATS", "ats_api"),
        ("ats_ashby", "Ashby ATS", "ats_api"),
        ("ats_smartrecruiters", "SmartRecruiters ATS", "ats_api"),
        ("ats_recruitee", "Recruitee ATS", "ats_api"),
        ("jsonld_careers", "Company Career Pages (JSON-LD)", "jsonld"),
        ("adzuna", "Adzuna Jobs API", "aggregator_api"),
        ("remotive", "Remotive", "aggregator_api"),
        ("himalayas", "Himalayas", "aggregator_api"),
        ("curated_feeds", "Curated Community Feeds", "feed"),
    ]
    for key, name, kind in rows:
        db.add(Source(key=key, display_name=name, kind=kind, globally_enabled=True, status="healthy"))
    db.commit()


def test_polite_http_client_etag_cache_and_retries():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
        if calls["count"] == 2:
            return httpx.Response(200, headers={"ETag": '"v1"'}, text='{"ok": true}')
        assert request.headers.get("If-None-Match") == '"v1"'
        return httpx.Response(304, headers={"ETag": '"v1"'})

    client = _make_client(handler)
    r1 = client.get("https://example.com/jobs.json")
    assert r1.status_code == 200
    assert r1.json() == {"ok": True}
    assert r1.from_cache is False

    r2 = client.get("https://example.com/jobs.json")
    assert r2.status_code == 200
    assert r2.from_cache is True
    assert r2.json() == {"ok": True}


def test_greenhouse_lever_ashby_adapters_quirks():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "boards-api.greenhouse.io" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "title": "Software Engineering Intern",
                            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                            "location": {"name": "Bengaluru, India"},
                            "content": "&lt;p&gt;Build &amp; ship APIs&lt;/p&gt;",
                            "updated_at": "2026-12-10T08:00:00Z",
                        }
                    ]
                },
            )
        if "api.lever.co" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "text": "ML Intern",
                        "hostedUrl": "https://jobs.lever.co/beta/2",
                        "categories": {"location": "Remote", "commitment": "Intern"},
                        "workplaceType": "remote",
                        "descriptionPlain": "Train models",
                        "createdAt": 1700000000000,
                    }
                ],
            )
        if "api.ashbyhq.com" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "title": "Product Design Intern",
                            "jobUrl": "https://jobs.ashbyhq.com/gamma/3",
                            "location": "San Francisco",
                            "isRemote": False,
                            "employmentType": "Intern",
                            "descriptionPlain": "Design systems",
                            "publishedAt": "2026-12-01T10:00:00Z",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    http = _make_client(handler)
    gh = GreenhouseAdapter(http_client=http).fetch(
        [], [{"id": str(uuid.uuid4()), "name": "Acme", "ats_type": "greenhouse", "ats_slug": "acme"}]
    )
    assert len(gh.jobs) == 1
    assert gh.jobs[0].description == "Build & ship APIs"
    assert gh.jobs[0].is_direct_ats is True

    lv = LeverAdapter(http_client=http).fetch(
        [], [{"id": str(uuid.uuid4()), "name": "Beta", "ats_type": "lever", "ats_slug": "beta"}]
    )
    assert len(lv.jobs) == 1
    assert lv.jobs[0].posted_at == datetime.fromtimestamp(1700000000, tz=timezone.utc).replace(tzinfo=None)
    assert lv.jobs[0].remote_flag is True

    ab = AshbyAdapter(http_client=http).fetch(
        [], [{"id": str(uuid.uuid4()), "name": "Gamma", "ats_type": "ashby", "ats_slug": "gamma"}]
    )
    assert len(ab.jobs) == 1
    assert ab.jobs[0].job_type == "Intern"


def test_smartrecruiters_and_recruitee_quirks():
    detail_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "unknownco/postings" in url:
            return httpx.Response(200, json={"totalFound": 0, "content": []})
        if "goodco/postings/101" in url:
            detail_calls["count"] += 1
            return httpx.Response(
                200,
                json={
                    "postingUrl": "https://jobs.smartrecruiters.com/goodco/101",
                    "applyUrl": "https://jobs.smartrecruiters.com/goodco/101/apply",
                    "jobAd": {"sections": {"jobDescription": {"text": "<p>Intern JD</p>"}}},
                },
            )
        if "goodco/postings" in url:
            items = [
                {
                    "id": "101",
                    "name": "Software Intern",
                    "location": {"city": "Pune", "country": "IN", "remote": False},
                    "releasedDate": "2026-12-05T00:00:00Z",
                    "typeOfEmployment": {"label": "Intern"},
                }
            ] + [
                {"id": str(200 + i), "name": f"Staff Architect {i}", "location": {"city": "Pune"}}
                for i in range(12)
            ]
            return httpx.Response(200, json={"totalFound": 13, "content": items})
        if "missing.recruitee.com" in url:
            raise httpx.ConnectError("DNS resolution failed", request=request)
        if "valid.recruitee.com" in url:
            return httpx.Response(
                200,
                json={
                    "offers": [
                        {
                            "title": "Data Analyst Intern",
                            "careers_url": "https://valid.recruitee.com/o/data-intern",
                            "location": "Remote",
                            "remote": True,
                            "description": "<p>Analyze SQL</p>",
                            "employment_type_code": "internship",
                            "published_at": "2026-12-02T12:00:00Z",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    http = _make_client(handler)
    sr = SmartRecruitersAdapter(http_client=http).fetch(
        [],
        [
            {"id": str(uuid.uuid4()), "name": "Unknown", "ats_type": "smartrecruiters", "ats_slug": "unknownco"},
            {"id": str(uuid.uuid4()), "name": "GoodCo", "ats_type": "smartrecruiters", "ats_slug": "goodco"},
        ],
    )
    assert sr.error is None
    assert len(sr.jobs) == 13
    # Only the intern posting triggered a detail call, skipping the 12 non-intern roles
    assert detail_calls["count"] == 1
    assert sr.jobs[0].description == "Intern JD"

    rec = RecruiteeAdapter(http_client=http).fetch(
        [],
        [
            {"id": str(uuid.uuid4()), "name": "Missing", "ats_type": "recruitee", "ats_slug": "missing"},
            {"id": str(uuid.uuid4()), "name": "Valid", "ats_type": "recruitee", "ats_slug": "valid"},
        ],
    )
    assert rec.error is None
    assert len(rec.jobs) == 1
    assert rec.jobs[0].title == "Data Analyst Intern"
    assert len(rec.company_outcomes) == 2
    assert rec.company_outcomes[0].success is False
    assert rec.company_outcomes[1].success is True


def test_jsonld_aggregators_and_curated_feeds():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://blocked.example.com/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /careers")
        if url == "https://ok.example.com/robots.txt":
            return httpx.Response(404)
        if url == "https://ok.example.com/careers":
            html = """
            <html><head>
            <script type="application/ld+json">
            {"@context":"https://schema.org","@graph":[
              {"@type":"JobPosting","title":"Backend Intern","url":"/jobs/1",
               "hiringOrganization":{"name":"OkCorp"},"jobLocationType":"TELECOMMUTE",
               "datePosted":"2026-12-01","description":"&lt;p&gt;Python APIs&lt;/p&gt;"}
            ]}
            </script></head></html>
            """
            return httpx.Response(200, text=html)
        if "api.adzuna.com" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Graduate Engineer",
                            "redirect_url": "https://adzuna.example/1",
                            "company": {"display_name": "FinTech Ltd"},
                            "location": {"display_name": "Mumbai"},
                            "description": "Entry level",
                            "created": "2026-12-01T00:00:00Z",
                        }
                    ]
                },
            )
        if "remotive.com" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "title": "Remote Intern",
                            "company_name": "CloudCo",
                            "url": "https://remotive.com/1",
                            "candidate_required_location": "Worldwide",
                            "description": "<p>React</p>",
                        }
                    ]
                },
            )
        if "himalayas.app" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "title": "Design Intern",
                            "companyName": "StudioX",
                            "applicationLink": "https://himalayas.app/1",
                            "locationRestrictions": ["India"],
                            "excerpt": "Figma",
                        }
                    ]
                },
            )
        if url == "https://feeds.example.com/internships.xml":
            return httpx.Response(
                200,
                text="<rss><channel><item><title>Stripe - SWE Intern</title><link>https://stripe.com/jobs/1</link></item></channel></rss>",
            )
        return httpx.Response(404)

    http = _make_client(handler)
    jld = JsonLdCareersAdapter(http_client=http).fetch(
        [],
        [
            {"id": str(uuid.uuid4()), "name": "Blocked", "ats_type": "jsonld", "careers_url": "https://blocked.example.com/careers"},
            {"id": str(uuid.uuid4()), "name": "OkCorp", "ats_type": "jsonld", "careers_url": "https://ok.example.com/careers"},
        ],
    )
    assert len(jld.jobs) == 1
    assert jld.jobs[0].canonical_url == "https://ok.example.com/jobs/1"
    assert jld.jobs[0].remote_flag is True

    # Missing credentials returns empty cleanly
    assert AdzunaAdapter(app_id="", api_key="", http_client=http).fetch(["intern"], []).jobs == []
    adz = AdzunaAdapter(app_id="id", api_key="key", http_client=http).fetch(["intern"], [])
    assert len(adz.jobs) == 1
    assert len(RemotiveAdapter(http_client=http).fetch(["intern"], []).jobs) == 1
    assert len(HimalayasAdapter(http_client=http).fetch(["intern"], []).jobs) == 1
    cf = CuratedFeedsAdapter(feed_urls=["https://feeds.example.com/internships.xml"], http_client=http).fetch([], [])
    assert len(cf.jobs) == 1
    assert cf.jobs[0].company == "Stripe"


def test_ats_detector_false_positive_and_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        if url == "https://acme.dev/careers":
            return httpx.Response(200, text='<a href="https://boards.greenhouse.io/acmedev">Jobs</a>')
        if "boards-api.greenhouse.io/v1/boards/acmedev/jobs" in url:
            return httpx.Response(200, json={"jobs": [{"title": "Intern"}]})
        if url == "https://fake.dev/careers":
            return httpx.Response(200, text='<a href="https://jobs.smartrecruiters.com/fake">Jobs</a>')
        if "api.smartrecruiters.com/v1/companies/fake/postings" in url:
            return httpx.Response(200, json={"totalFound": 0, "content": []})
        return httpx.Response(404)

    http = _make_client(handler)
    ok_res = detect_company_ats("https://acme.dev/careers", http_client=http)
    assert ok_res.status == "verified"
    assert ok_res.ats_type == "greenhouse"
    assert ok_res.ats_slug == "acmedev"

    fp_res = detect_company_ats("https://fake.dev/careers", http_client=http)
    assert fp_res.status == "unsupported"

    blocked = detect_company_ats("https://www.linkedin.com/jobs", http_client=http)
    assert blocked.is_blocklisted is True
    assert blocked.status == "unsupported"

    ok_probe, _ = probe_ats_endpoint("smartrecruiters", "fake", http_client=http)
    assert ok_probe is False


def test_circuit_breaker_company_broken_and_ingest_isolation():
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    _seed_sources(db)

    comp = Company(id=uuid.uuid4(), name="FlakyCo", status="verified", ats_type="greenhouse", ats_slug="flaky")
    db.add(comp)
    db.commit()

    # 3 consecutive source failures trip circuit breaker to 'down'
    for _ in range(3):
        record_source_outcome(db, "ats_recruitee", success=False, error="timeout")
    db.commit()
    assert db.query(Source).filter(Source.key == "ats_recruitee").first().status == "down"

    # Health probe recovers it
    class _HealthyProbeAdapter(SourceAdapter):
        key = "ats_recruitee"
        kind = "ats_api"

        def fetch(self, queries, companies, **kwargs):
            return FetchResult()

        def health_probe(self) -> bool:
            return True

    orig_rec = get_adapter("ats_recruitee")
    register_adapter(_HealthyProbeAdapter())
    try:
        probed = probe_down_sources(db)
        assert probed["ats_recruitee"] is True
        assert db.query(Source).filter(Source.key == "ats_recruitee").first().status == "healthy"
    finally:
        if orig_rec is not None:
            register_adapter(orig_rec)

    # 3 consecutive company failures mark company 'broken'
    for _ in range(3):
        record_company_outcome(db, comp.id, success=False)
    db.commit()
    assert db.query(Company).filter(Company.id == comp.id).first().status == "broken"

    # Killing one adapter in run_ingest does not fail the run
    class _FailingAdapter(SourceAdapter):
        key = "remotive"
        kind = "aggregator_api"

        def fetch(self, queries, companies, **kwargs):
            return FetchResult(error="upstream 503")

    from sources.base import RawJob

    class _OkAdapter(SourceAdapter):
        key = "himalayas"
        kind = "aggregator_api"

        def fetch(self, queries, companies, **kwargs):
            return FetchResult(
                jobs=[
                    RawJob(
                        title="SWE Intern",
                        company="HimCo",
                        canonical_url="https://himalayas.app/jobs/1",
                        source_key="himalayas",
                    )
                ],
                fetched_count=1,
            )

    orig_rem = get_adapter("remotive")
    orig_him = get_adapter("himalayas")
    register_adapter(_FailingAdapter())
    register_adapter(_OkAdapter())
    try:
        run = PipelineRun(id=uuid.uuid4(), trigger="manual", status="running", stage="ingest")
        db.add(run)
        db.commit()
        summary = run_ingest(db, run.id, target_sources=["remotive", "himalayas"], dry_run=True)
        assert len(summary["errors"]) == 1
        assert "remotive" in summary["errors"][0]
        assert summary["kept"] == 1
    finally:
        if orig_rem is not None:
            register_adapter(orig_rem)
        if orig_him is not None:
            register_adapter(orig_him)
        db.close()
        engine.dispose()


def test_csv_import_and_suggest_endpoint(monkeypatch):
    engine, SessionLocal = _setup_sqlite()
    db = SessionLocal()
    _seed_sources(db)

    csv_data = "name,careers_url,region,industry\nStripe,https://stripe.com/jobs,US,Fintech\nStripe,https://stripe.com/jobs,US,Fintech\n"
    stats = import_companies_csv(db, csv_data, run_detection=False)
    assert stats["imported"] == 1
    assert stats["skipped_duplicate"] == 1

    user = User(id=uuid.uuid4(), email="u1@example.com", role="user", status="active", onboarding_step=8)
    db.add(user)
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user

    from sources.detector import DetectionResult

    def fake_detect(raw: str, **_kwargs):
        if "linear.app" in raw:
            return DetectionResult(
                name="Linear",
                domain="linear.app",
                careers_url="https://linear.app/careers",
                ats_type="ashby",
                ats_slug="linear",
                status="verified",
                job_count=5,
            )
        return DetectionResult(
            name=raw,
            domain="unknown.example",
            careers_url=None,
            status="unsupported",
            reason="No ATS detected",
        )

    monkeypatch.setattr("routers.sources_companies.detect_company_ats", fake_detect)

    try:
        with TestClient(app) as client:
            # 1: Auto-approved verified company
            r1 = client.post("/api/companies/suggest", json={"name_or_url": "https://linear.app/careers"})
            assert r1.status_code == 200
            assert r1.json()["status"] == "approved"
            assert r1.json()["company"]["ats_type"] == "ashby"

            # 2: Duplicate of imported Stripe
            r2 = client.post("/api/companies/suggest", json={"name_or_url": "Stripe"})
            assert r2.status_code == 200
            assert r2.json()["status"] == "duplicate"

            # 3-5: Queued as open
            for i in range(3):
                ri = client.post("/api/companies/suggest", json={"name_or_url": f"UnknownCo {i}"})
                assert ri.status_code == 200
                assert ri.json()["status"] == "open"

            # 6th suggestion same day -> 429 rate limit
            r6 = client.post("/api/companies/suggest", json={"name_or_url": "SixthCo"})
            assert r6.status_code == 429
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
