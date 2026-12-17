"""Tests for Supabase JWT verification, auto-provisioning, and DB-backed RBAC."""

from __future__ import annotations

import os
import sys
import time
import uuid

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auth.dependencies import get_current_user, require_active_user, require_admin
from config.settings import settings
from db.database import get_db
from db.models import Base, User

JWT_SECRET = "test-supabase-jwt-secret-at-least-32-chars-long"


def _make_token(
    sub: str,
    email: str = "user@example.com",
    email_verified: bool = True,
    aud: str = "authenticated",
    exp_offset: int = 3600,
    extra: dict | None = None,
    secret: str = JWT_SECRET,
) -> str:
    payload = {
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "aud": aud,
        "exp": int(time.time()) + exp_offset,
        "user_metadata": {"full_name": "Test User"},
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.fixture()
def auth_client(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    monkeypatch.setattr(settings, "admin_emails", "admin@example.com,admin-unverified@example.com")

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    app = FastAPI()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    @app.get("/me-any")
    def me_any(user: User = Depends(get_current_user)):
        return {"id": str(user.id), "role": user.role, "status": user.status}

    @app.get("/active-only")
    def active_only(user: User = Depends(require_active_user)):
        return {"id": str(user.id)}

    @app.get("/admin-only")
    def admin_only(user: User = Depends(require_admin)):
        return {"id": str(user.id)}

    return TestClient(app), TestingSession


def test_auto_provisions_pending_user_and_blocks_active_routes(auth_client):
    client, _ = auth_client
    uid = str(uuid.uuid4())
    tok = _make_token(uid, email="alice@example.com")

    res = client.get("/me-any", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 200
    assert res.json()["status"] == "pending"
    assert res.json()["role"] == "user"

    res_active = client.get("/active-only", headers={"Authorization": f"Bearer {tok}"})
    assert res_active.status_code == 403
    assert res_active.json()["detail"]["code"] == "invite_required"


def test_admin_promotion_requires_verified_email_and_allowlist(auth_client):
    client, _ = auth_client

    # Unverified admin email must NOT be promoted
    uid1 = str(uuid.uuid4())
    tok1 = _make_token(uid1, email="admin-unverified@example.com", email_verified=False)
    res1 = client.get("/me-any", headers={"Authorization": f"Bearer {tok1}"})
    assert res1.status_code == 200
    assert res1.json()["role"] == "user"

    # Verified admin email IS promoted
    uid2 = str(uuid.uuid4())
    tok2 = _make_token(uid2, email="admin@example.com", email_verified=True)
    res2 = client.get("/me-any", headers={"Authorization": f"Bearer {tok2}"})
    assert res2.status_code == 200
    assert res2.json()["role"] == "admin"


def test_rejects_expired_tampered_wrong_aud_and_query_param_tokens(auth_client):
    client, _ = auth_client
    uid = str(uuid.uuid4())

    expired = _make_token(uid, exp_offset=-60)
    assert client.get("/me-any", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    wrong_aud = _make_token(uid, aud="anon")
    assert client.get("/me-any", headers={"Authorization": f"Bearer {wrong_aud}"}).status_code == 401

    tampered = _make_token(uid, secret="wrong-secret-01234567890123456789")
    assert client.get("/me-any", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # ?token= query param must NEVER be accepted
    valid = _make_token(uid)
    assert client.get(f"/me-any?token={valid}").status_code == 401


def test_require_admin_checks_db_role_not_jwt_claims(auth_client):
    client, SessionLocal = auth_client
    uid = uuid.uuid4()
    with SessionLocal() as db:
        db.add(User(id=uid, email="bob@example.com", role="user", status="active"))
        db.commit()

    # Even with role='admin' in JWT, DB role='user' is rejected
    tok = _make_token(str(uid), email="bob@example.com", extra={"role": "admin"})
    res = client.get("/admin-only", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 403
