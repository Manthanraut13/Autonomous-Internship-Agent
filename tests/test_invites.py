"""Tests for invite redemption, expiry/revocation, rate limiting, and concurrency."""

from __future__ import annotations

import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
from db.database import get_db
from db.models import AuditLog, Base, InviteCode, User
from main import app
from routers import auth_invites

JWT_SECRET = "test-invite-jwt-secret-at-least-32-chars-long"


def _token(uid: uuid.UUID, email: str) -> str:
    return jwt.encode(
        {
            "sub": str(uid),
            "email": email,
            "email_verified": True,
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        JWT_SECRET,
        algorithm="HS256",
    )


@pytest.fixture()
def invite_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", JWT_SECRET)
    auth_invites._invite_ip_limiter._failures.clear()
    auth_invites._invite_user_limiter._failures.clear()

    db_file = tmp_path / "invites.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app), SessionLocal
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def test_redeem_valid_invite_activates_user_and_logs_audit(invite_env):
    client, SessionLocal = invite_env
    uid = uuid.uuid4()
    tok = _token(uid, "invitee@example.com")

    with SessionLocal() as db:
        db.add(InviteCode(code="BETA-2026", max_uses=2, used_count=0))
        db.commit()

    me_before = client.get("/api/me", headers={"Authorization": f"Bearer {tok}"})
    assert me_before.status_code == 200
    assert me_before.json()["status"] == "pending"

    res = client.post(
        "/api/invites/redeem",
        json={"code": "BETA-2026"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "active"

    with SessionLocal() as db:
        inv = db.query(InviteCode).filter(InviteCode.code == "BETA-2026").one()
        assert inv.used_count == 1
        user = db.query(User).filter(User.id == uid).one()
        assert user.status == "active"
        assert user.invite_id == inv.id
        audit = db.query(AuditLog).filter(AuditLog.action == "invite.redeem").one()
        assert audit.actor_id == uid


def test_rejects_expired_revoked_and_rate_limited_invites(invite_env):
    client, SessionLocal = invite_env
    uid = uuid.uuid4()
    tok = _token(uid, "user2@example.com")
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)

    with SessionLocal() as db:
        db.add(InviteCode(code="EXPIRED", max_uses=5, expires_at=past))
        db.add(InviteCode(code="REVOKED", max_uses=5, revoked=True))
        db.commit()

    r1 = client.post("/api/invites/redeem", json={"code": "EXPIRED"}, headers={"Authorization": f"Bearer {tok}"})
    assert r1.status_code == 400
    assert "expired" in r1.json()["detail"].lower()

    r2 = client.post("/api/invites/redeem", json={"code": "REVOKED"}, headers={"Authorization": f"Bearer {tok}"})
    assert r2.status_code == 400
    assert "revoked" in r2.json()["detail"].lower()

    for _ in range(3):
        client.post("/api/invites/redeem", json={"code": "NOPE"}, headers={"Authorization": f"Bearer {tok}"})

    r_locked = client.post("/api/invites/redeem", json={"code": "NOPE"}, headers={"Authorization": f"Bearer {tok}"})
    assert r_locked.status_code == 429


def test_concurrent_redemption_respects_max_uses_one(invite_env):
    client, SessionLocal = invite_env
    u1, u2 = uuid.uuid4(), uuid.uuid4()
    t1, t2 = _token(u1, "u1@example.com"), _token(u2, "u2@example.com")

    with SessionLocal() as db:
        db.add(User(id=u1, email="u1@example.com", status="pending"))
        db.add(User(id=u2, email="u2@example.com", status="pending"))
        db.add(InviteCode(code="SINGLE-USE", max_uses=1, used_count=0))
        db.commit()

    def _attempt(tok: str) -> int:
        return client.post(
            "/api/invites/redeem",
            json={"code": "SINGLE-USE"},
            headers={"Authorization": f"Bearer {tok}"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(_attempt, [t1, t2]))

    assert sorted(statuses) == [200, 400]
    with SessionLocal() as db:
        inv = db.query(InviteCode).filter(InviteCode.code == "SINGLE-USE").one()
        assert inv.used_count == 1
