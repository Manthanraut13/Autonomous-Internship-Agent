"""
tools/crypto.py
---------------
Fernet symmetric encryption helpers for per-user BYO API keys.
"""

from __future__ import annotations

from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from config.settings import settings


def _get_fernet(secret: Optional[str] = None) -> Fernet:
    key = secret if secret is not None else getattr(settings, "key_encryption_secret", None)
    if not key:
        raise RuntimeError("KEY_ENCRYPTION_SECRET is not configured")
    try:
        return Fernet(key.encode("utf-8") if isinstance(key, str) else key)
    except Exception as exc:
        raise ValueError("Invalid Fernet KEY_ENCRYPTION_SECRET") from exc


def encrypt_secret(plaintext: str, secret: Optional[str] = None) -> str:
    """Encrypt a plaintext API key and return a URL-safe Fernet token string."""
    if not plaintext or not isinstance(plaintext, str):
        raise ValueError("Plaintext secret must be a non-empty string")
    f = _get_fernet(secret)
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, secret: Optional[str] = None) -> str:
    """Decrypt a Fernet token string back into the plaintext API key."""
    if not ciphertext or not isinstance(ciphertext, str):
        raise ValueError("Ciphertext must be a non-empty string")
    f = _get_fernet(secret)
    try:
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt secret: invalid token or key") from exc


def mask_last4(plaintext: str) -> str:
    """Return the last 4 characters of a secret for safe UI display."""
    cleaned = (plaintext or "").strip()
    if len(cleaned) <= 4:
        return cleaned
    return cleaned[-4:]
