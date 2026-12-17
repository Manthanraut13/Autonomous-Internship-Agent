"""
tools/log_filter.py
-------------------
Logging filter that redacts API keys, Bearer tokens, JWTs, and Fernet tokens
before log records leave the process.
"""

from __future__ import annotations

import logging
import re
from typing import Iterable

_PATTERNS = [
    # Groq API keys
    (re.compile(r"\bgsk_[A-Za-z0-9_\-]{8,}\b"), "gsk_[REDACTED]"),
    # Fernet tokens
    (re.compile(r"\bgAAAAAB[A-Za-z0-9_\-=]{12,}\b"), "[FERNET_REDACTED]"),
    # Bearer headers
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\._\-]{8,}", re.IGNORECASE), r"\1[REDACTED]"),
    # Raw JWTs (3 dot-separated base64url segments starting with eyJ)
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\b"), "[JWT_REDACTED]"),
]


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact known secret patterns and explicit secret strings from text."""
    if not text:
        return text
    result = text
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    for secret in extra_secrets:
        if secret and len(secret) >= 6 and secret in result:
            result = result.replace(secret, "[SECRET_REDACTED]")
    return result


class SecretRedactingFilter(logging.Filter):
    """Attach to loggers/handlers to scrub secrets from msg and args."""

    def __init__(self, extra_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._extra_secrets = tuple(s for s in extra_secrets if s)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg, self._extra_secrets)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(a, self._extra_secrets) if isinstance(a, str) else a
                    for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v, self._extra_secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True
