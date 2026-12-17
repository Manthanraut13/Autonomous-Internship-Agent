"""
Tiers 1-4 security, validation, cleanup, PII-stripping, and Groq REST fallback
tests for `POST /api/profile/resume` (Feature F2).

Covers:
  - PDF validation boundaries (1p, 10p, 11p, non-PDF magic bytes, empty, >5 MB,
    corrupt/truncated %PDF-, parse TimeoutError)
  - Zero temporary `.pdf` file leftovers in `tempfile.gettempdir()` across all
    success and failure paths
  - Changed resume resets `UserProfile.profile_embedding` to None
  - PII stripping (`email`, `phone`, `URL`, `Address:`, postal code) before
    any outbound Groq REST payload and inside `profile_digest`
  - Groq REST fallback when `GROQ_API_KEY` is unset, when IST-day `LlmUsage`
    (`key_source='shared'`) hits/exceeds the 80% ceiling (20% reserve), and on
    Groq HTTP 500 / malformed JSON / timeout
  - `LlmUsage` accounting on successful Groq structuring call
  - Rate limiting (`429`) with zero leaked temp `.pdf` files
"""

from __future__ import annotations

import glob
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import fitz
import httpx
import jwt
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
from db.database import get_db
from db.models import Base, LlmUsage, User, UserProfile
from main import app
from tools import resume_parser

JWT_SECRET = "test-upload-security-jwt-secret-at-least-32-chars"
GROQ_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


def _ist_today():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).date()


def make_token(uid: uuid.UUID, email: str, *, name: str = "Upload Tester") -> str:
    return jwt.encode(
        {
            "sub": str(uid),
            "email": email,
            "email_verified": True,
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
            "user_metadata": {"full_name": name},
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def auth_headers(uid: uuid.UUID, email: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {make_token(uid, email)}"}


def make_pdf_bytes(text: str = "Python FastAPI React PostgreSQL", *, pages: int = 1) -> bytes:
    doc = fitz.open()
    for idx in range(pages):
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), f"{text}\nPage {idx + 1}")
    data = doc.tobytes()
    doc.close()
    return data


def _snapshot_temp_pdfs() -> set[str]:
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "*.pdf")))


def _clear_profile_rate_limiters() -> None:
    try:
        import routers.profile as profile_router  # type: ignore
    except ImportError:
        return
    for attr in vars(profile_router).values():
        if hasattr(attr, "_failures") and isinstance(attr._failures, dict):
            attr._failures.clear()


@pytest.fixture()
def upload_env(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "testing", True)
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    _clear_profile_rate_limiters()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db():
        db = TestingSession()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app), TestingSession
    finally:
        _clear_profile_rate_limiters()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def _seed_active_user(SessionLocal, *, status: str = "active") -> tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    email = f"uploader-{uid.hex[:8]}@example.com"
    with SessionLocal() as db:
        db.add(User(id=uid, email=email, name="Upload Tester", role="user", status=status))
        db.commit()
    return uid, email


def _post_resume(client: TestClient, hdrs: Dict[str, str], content: bytes, filename: str = "resume.pdf"):
    return client.post(
        "/api/profile/resume",
        files={"file": (filename, content, "application/pdf")},
        headers=hdrs,
    )


# =========================================================================== #
# 1. Auth Gating & PDF Validation Boundaries + Zero Temp-File Leftovers       #
# =========================================================================== #


def test_upload_requires_active_auth(upload_env):
    client, SessionLocal = upload_env
    pdf = make_pdf_bytes("Python FastAPI")

    assert _post_resume(client, {}, pdf).status_code == 401

    pending_uid, pending_email = _seed_active_user(SessionLocal, status="pending")
    res_pending = _post_resume(client, auth_headers(pending_uid, pending_email), pdf)
    assert res_pending.status_code == 403
    assert res_pending.json()["detail"]["code"] == "invite_required"


def test_upload_valid_1_page_pdf_populates_profile_and_cleans_temp_file(upload_env):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    pdf = make_pdf_bytes(
        "Backend Engineering Intern\n"
        "Education\nB.Tech Computer Science\n"
        "Experience\nSoftware Intern working with Python, FastAPI, React, PostgreSQL\n",
        pages=1,
    )

    before = _snapshot_temp_pdfs()
    res = _post_resume(client, auth_headers(uid, email), pdf)
    after = _snapshot_temp_pdfs()

    assert after - before == set()
    assert res.status_code == 200
    body = res.json()
    assert body["user_id"] == str(uid)
    assert body["has_resume"] is True
    assert isinstance(body["resume_hash"], str) and len(body["resume_hash"]) == 64
    assert body["llm_structured"] is False
    for skill in ("Python", "FastAPI", "React", "PostgreSQL"):
        assert skill in body["skills"]


def test_upload_10_page_boundary_succeeds_and_11_page_rejected(upload_env):
    client, SessionLocal = upload_env
    uid_10, email_10 = _seed_active_user(SessionLocal)
    uid_11, email_11 = _seed_active_user(SessionLocal)

    pdf_10 = make_pdf_bytes("Python SQL Docker", pages=resume_parser.MAX_PDF_PAGES)
    before = _snapshot_temp_pdfs()
    r10 = _post_resume(client, auth_headers(uid_10, email_10), pdf_10)
    assert _snapshot_temp_pdfs() - before == set()
    assert r10.status_code == 200

    pdf_11 = make_pdf_bytes("Python SQL Docker", pages=resume_parser.MAX_PDF_PAGES + 1)
    before = _snapshot_temp_pdfs()
    r11 = _post_resume(client, auth_headers(uid_11, email_11), pdf_11)
    assert _snapshot_temp_pdfs() - before == set()
    assert r11.status_code in (400, 422)


def test_upload_rejects_non_pdf_empty_oversized_and_corrupt_with_zero_temp_files(upload_env):
    client, SessionLocal = upload_env

    bad_payloads = [
        ("spoofed_docx.pdf", b"PK\x03\x04Not really a PDF document"),
        ("plain_text.pdf", b"Jane Doe\nSkills: Python, SQL"),
        ("empty.pdf", b""),
        ("oversized.pdf", b"%PDF-1.4\n" + b"A" * (resume_parser.MAX_PDF_BYTES + 100)),
        ("corrupt.pdf", b"%PDF-1.7\n%corrupt-truncated-stream-without-xref"),
    ]

    for filename, payload in bad_payloads:
        uid, email = _seed_active_user(SessionLocal)
        before = _snapshot_temp_pdfs()
        res = _post_resume(client, auth_headers(uid, email), payload, filename=filename)
        after = _snapshot_temp_pdfs()
        assert after - before == set(), f"Temp PDF leaked for {filename}"
        assert res.status_code in (400, 413, 422), f"Unexpected status {res.status_code} for {filename}"


def test_upload_parse_timeout_rejected_cleanly_with_zero_temp_files(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    pdf = make_pdf_bytes("Python FastAPI")

    def _raise_timeout(*_args, **_kwargs):
        raise TimeoutError("PDF parsing exceeded 10.0s timeout")

    monkeypatch.setattr(resume_parser, "extract_text_from_pdf_bytes", _raise_timeout)
    try:
        import routers.profile as profile_router  # type: ignore

        if hasattr(profile_router, "extract_text_from_pdf_bytes"):
            monkeypatch.setattr(profile_router, "extract_text_from_pdf_bytes", _raise_timeout)
    except ImportError:
        pass

    before = _snapshot_temp_pdfs()
    res = _post_resume(client, auth_headers(uid, email), pdf)
    after = _snapshot_temp_pdfs()

    assert after - before == set()
    assert res.status_code in (408, 422, 504)


def test_upload_changed_resume_resets_profile_embedding(upload_env):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)

    with SessionLocal() as db:
        db.add(
            UserProfile(
                user_id=uid,
                resume_text="Old resume text",
                resume_hash="0" * 64,
                headline="Old Headline",
                skills=["Java"],
                education=[],
                experience=[],
                experience_level="intern",
                profile_digest="Old digest",
                profile_embedding=[0.42] * 384,
            )
        )
        db.commit()

    new_pdf = make_pdf_bytes("Updated Resume\nSkills: Python, FastAPI, Docker")
    before = _snapshot_temp_pdfs()
    res = _post_resume(client, auth_headers(uid, email), new_pdf)
    assert _snapshot_temp_pdfs() - before == set()

    assert res.status_code == 200
    with SessionLocal() as db:
        prof = db.query(UserProfile).filter(UserProfile.user_id == uid).one()
        assert prof.resume_hash != "0" * 64
        assert prof.profile_embedding is None


# =========================================================================== #
# 2. PII Stripping Before Groq REST & Profile Digest                          #
# =========================================================================== #


def test_pii_stripped_before_groq_rest_and_from_profile_digest(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)

    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_secret_key")
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    pii_text = (
        "Alice Candidate\n"
        "Email: alice.secret@example.edu\n"
        "Phone: +91 98765 43210\n"
        "GitHub: https://github.com/alicesecret\n"
        "LinkedIn: linkedin.com/in/alicesecret\n"
        "Address: 42 Secret Lane, Indiranagar\n"
        "PIN: 560001\n"
        "Education\nB.Tech Computer Science\n"
        "Experience\nBuilt backend services using Python, FastAPI, Docker, and Figma.\n"
    )
    pdf = make_pdf_bytes(pii_text)

    groq_structured = {
        "headline": "CS Student & Backend Intern",
        "skills": ["Python", "FastAPI", "Docker", "Figma"],
        "education": [{"summary": "B.Tech Computer Science"}],
        "experience": [{"summary": "Built backend services"}],
        "experience_level": "intern",
    }

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_COMPLETIONS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(groq_structured)}}],
                    "usage": {"prompt_tokens": 220, "completion_tokens": 85},
                },
            )
        )

        before = _snapshot_temp_pdfs()
        res = _post_resume(client, auth_headers(uid, email), pdf)
        assert _snapshot_temp_pdfs() - before == set()

    assert res.status_code == 200
    body = res.json()
    assert body["llm_structured"] is True
    assert groq_route.call_count == 1

    outbound_raw = groq_route.calls[0].request.content.decode("utf-8", errors="ignore")
    digest_text = body.get("profile_digest") or ""

    sensitive_tokens = [
        "alice.secret@example.edu",
        "98765 43210",
        "+91 98765 43210",
        "alicesecret",
        "42 Secret Lane",
        "560001",
    ]
    for secret in sensitive_tokens:
        assert secret not in outbound_raw, f"PII '{secret}' leaked to Groq REST payload"
        assert secret not in digest_text, f"PII '{secret}' leaked into profile_digest"


# =========================================================================== #
# 3. Groq REST Fallback & 20% Reserve Enforcement                             #
# =========================================================================== #


def test_groq_unset_falls_back_to_rule_only_without_http_calls(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    monkeypatch.setattr(settings, "groq_api_key", None)

    pdf = make_pdf_bytes("Skills: Python, SQL, Figma, Excel")
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_COMPLETIONS_URL).mock(
            return_value=httpx.Response(200, json={})
        )
        res = _post_resume(client, auth_headers(uid, email), pdf)

    assert res.status_code == 200
    assert res.json()["llm_structured"] is False
    assert groq_route.call_count == 0


def test_groq_below_80_percent_calls_groq_and_logs_llm_usage(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_key")
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    today_ist = _ist_today()
    with SessionLocal() as db:
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=today_ist,
                model=settings.groq_model,
                key_source="shared",
                calls=4,
                tokens_in=40_000,
                tokens_out=10_000,  # 50,000 / 200,000 = 25% (< 80% threshold)
            )
        )
        db.commit()

    pdf = make_pdf_bytes("Machine Learning Intern\nSkills: Python, PyTorch, SQL")
    groq_payload = {
        "headline": "Machine Learning Intern",
        "skills": ["Python", "PyTorch", "SQL"],
        "education": [],
        "experience": [{"summary": "ML research project"}],
        "experience_level": "intern",
    }

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_COMPLETIONS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(groq_payload)}}],
                    "usage": {"prompt_tokens": 310, "completion_tokens": 115},
                },
            )
        )
        res = _post_resume(client, auth_headers(uid, email), pdf)

    assert res.status_code == 200
    body = res.json()
    assert body["llm_structured"] is True
    assert groq_route.call_count == 1

    with SessionLocal() as db:
        rows = db.query(LlmUsage).filter(LlmUsage.date == today_ist).all()
        total_tokens = sum(r.tokens_in + r.tokens_out for r in rows)
        assert total_tokens >= 50_425


def test_groq_one_token_below_80_percent_reserve_still_calls_groq(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_key")
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    budget_cap = int(200_000 * 0.80)  # 160,000
    assert budget_cap - 1 == 159_999

    today_ist = _ist_today()
    with SessionLocal() as db:
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=today_ist,
                model=settings.groq_model,
                key_source="shared",
                calls=19,
                tokens_in=140_000,
                tokens_out=19_999,  # 159,999 = budget_cap - 1 (just below 80% reserve)
            )
        )
        db.commit()

    pdf = make_pdf_bytes("Backend Intern\nSkills: Python, FastAPI, PostgreSQL")
    groq_payload = {
        "headline": "Backend Intern",
        "skills": ["Python", "FastAPI", "PostgreSQL"],
        "education": [],
        "experience": [{"summary": "REST API internship"}],
        "experience_level": "intern",
    }

    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_COMPLETIONS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(groq_payload)}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 45},
                },
            )
        )
        before = _snapshot_temp_pdfs()
        res = _post_resume(client, auth_headers(uid, email), pdf)
        assert _snapshot_temp_pdfs() - before == set()

    assert res.status_code == 200
    assert res.json()["llm_structured"] is True
    assert groq_route.call_count == 1


@pytest.mark.parametrize("used_in,used_out", [(140_000, 20_000), (145_000, 25_000)])
def test_groq_at_or_above_80_percent_reserve_skips_groq(upload_env, monkeypatch, used_in, used_out):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_key")
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    with SessionLocal() as db:
        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=None,
                date=_ist_today(),
                model=settings.groq_model,
                key_source="shared",
                calls=20,
                tokens_in=used_in,
                tokens_out=used_out,
            )
        )
        db.commit()

    pdf = make_pdf_bytes("Product Intern\nSkills: Product Management, Figma, SQL")
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="testserver").pass_through()
        groq_route = mock.post(GROQ_COMPLETIONS_URL).mock(
            return_value=httpx.Response(200, json={})
        )
        before = _snapshot_temp_pdfs()
        res = _post_resume(client, auth_headers(uid, email), pdf)
        assert _snapshot_temp_pdfs() - before == set()

    assert res.status_code == 200
    assert res.json()["llm_structured"] is False
    assert groq_route.call_count == 0


def test_groq_500_malformed_json_and_timeout_fall_back_gracefully(upload_env, monkeypatch):
    client, SessionLocal = upload_env
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_key")
    monkeypatch.setattr(settings, "groq_daily_token_limit", 200_000)

    pdf = make_pdf_bytes("Data Science Intern\nSkills: Python, Pandas, SQL")

    failure_responses: list[Any] = [
        httpx.Response(500, json={"error": "upstream failure"}),
        httpx.Response(200, json={"choices": [{"message": {"content": "{not-valid-json"}}]}),
        httpx.TimeoutException("Groq request timed out"),
    ]

    for side_effect in failure_responses:
        uid, email = _seed_active_user(SessionLocal)
        with respx.mock(assert_all_called=False) as mock:
            mock.route(host="testserver").pass_through()
            if isinstance(side_effect, Exception):
                mock.post(GROQ_COMPLETIONS_URL).mock(side_effect=side_effect)
            else:
                mock.post(GROQ_COMPLETIONS_URL).mock(return_value=side_effect)

            before = _snapshot_temp_pdfs()
            res = _post_resume(client, auth_headers(uid, email), pdf)
            assert _snapshot_temp_pdfs() - before == set()

        assert res.status_code == 200
        body = res.json()
        assert body["llm_structured"] is False
        assert "Python" in body["skills"]


# =========================================================================== #
# 4. Rate Limiting (429) with Zero Temp-File Leftovers                        #
# =========================================================================== #


def test_resume_upload_rate_limiting_returns_429_and_cleans_temp_files(upload_env):
    client, SessionLocal = upload_env
    uid, email = _seed_active_user(SessionLocal)
    hdrs = auth_headers(uid, email)
    pdf = make_pdf_bytes("Software Intern\nSkills: Python, SQL")

    before = _snapshot_temp_pdfs()
    statuses = []
    for _ in range(30):
        res = _post_resume(client, hdrs, pdf)
        statuses.append(res.status_code)
        if res.status_code == 429:
            break
    after = _snapshot_temp_pdfs()

    assert after - before == set()
    assert 429 in statuses
