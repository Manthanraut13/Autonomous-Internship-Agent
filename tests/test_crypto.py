"""Tests for Fernet encryption/decryption and secret log redaction."""

from __future__ import annotations

import logging
import os
import sys

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.crypto import decrypt_secret, encrypt_secret, mask_last4
from tools.log_filter import SecretRedactingFilter, redact_text


def test_fernet_encrypt_decrypt_roundtrip_and_wrong_key():
    key1 = Fernet.generate_key().decode("utf-8")
    key2 = Fernet.generate_key().decode("utf-8")
    raw = "gsk_test_secret_1234567890abcdef"

    ct = encrypt_secret(raw, secret=key1)
    assert ct != raw
    assert decrypt_secret(ct, secret=key1) == raw
    assert mask_last4(raw) == "cdef"

    with pytest.raises(ValueError):
        decrypt_secret(ct, secret=key2)


def test_secret_redacting_filter_scrubs_keys_jwts_and_fernet():
    raw_key = "gsk_supersecretkey1234567890"
    jwt_tok = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.signaturepart12345"
    fernet_tok = "gAAAAABnTestFernetTokenPayload1234567890=="

    redacted = redact_text(
        f"Authorization: Bearer {jwt_tok} key={raw_key} enc={fernet_tok}"
    )
    assert raw_key not in redacted
    assert jwt_tok not in redacted
    assert fernet_tok not in redacted

    filt = SecretRedactingFilter(extra_secrets=["my-custom-secret-value"])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Attempt with %s and %s",
        args=(raw_key, "my-custom-secret-value"),
        exc_info=None,
    )
    assert filt.filter(record) is True
    formatted = record.getMessage()
    assert raw_key not in formatted
    assert "my-custom-secret-value" not in formatted
