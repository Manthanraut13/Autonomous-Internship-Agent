"""
auth/supabase_jwt.py
--------------------
Verifies Supabase Auth Bearer JWTs (HS256 via SUPABASE_JWT_SECRET or RS256/ES256
via Supabase JWKS). Enforces signature, expiration, and `aud == "authenticated"`.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import jwt
from fastapi import HTTPException, status

from config.settings import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SupabaseClaims:
    """Normalized claims extracted from a verified Supabase JWT."""

    sub: uuid.UUID
    email: str
    name: Optional[str]
    email_verified: bool


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    """Cache PyJWKClient per Supabase JWKS endpoint."""
    return jwt.PyJWKClient(jwks_url, cache_keys=True)


def verify_supabase_jwt(token: str) -> SupabaseClaims:
    """Verify a Supabase JWT and return normalized claims or raise 401."""
    if not token or not isinstance(token, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )

    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "HS256").upper()
    except jwt.PyJWTError as exc:
        logger.warning("Malformed JWT header: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        ) from exc

    try:
        if alg.startswith("HS"):
            secret = settings.supabase_jwt_secret
            if not secret:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="SUPABASE_JWT_SECRET is not configured",
                )
            payload = jwt.decode(
                token,
                secret,
                algorithms=[alg],
                audience="authenticated",
                leeway=60,
                options={"require": ["exp", "sub"]},
            )
        else:
            if not settings.supabase_url:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="SUPABASE_URL is not configured for JWKS verification",
                )
            jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            signing_key = _get_jwks_client(jwks_url).get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
                leeway=60,
                options={"require": ["exp", "sub"]},
            )
    except HTTPException:
        raise
    except jwt.PyJWTError as exc:
        logger.warning("JWT verification failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc

    try:
        sub_uuid = uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid subject claim in token",
        ) from exc

    email = str(payload.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing required email claim",
        )

    user_meta = payload.get("user_metadata") or {}
    if not isinstance(user_meta, dict):
        user_meta = {}

    name = user_meta.get("full_name") or user_meta.get("name")
    email_verified = bool(
        payload.get("email_verified")
        if "email_verified" in payload
        else user_meta.get("email_verified", False)
    )

    return SupabaseClaims(
        sub=sub_uuid,
        email=email,
        name=str(name).strip() if name else None,
        email_verified=email_verified,
    )
