"""
Phase 0 tests for config/settings.py decoupling and safety guards (T0.6).
"""

from __future__ import annotations

import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import Settings


ENV_KEYS_TO_CLEAR = (
    "GROQ_API_KEY",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_PHONE_NUMBER",
    "USER_WHATSAPP_NUMBER",
    "DATABASE_URL",
    "DB_USE_NULLPOOL",
    "USE_PGVECTOR",
    "TESTING",
    "ADMIN_EMAILS",
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_JWT_SECRET",
    "SUPABASE_SERVICE_ROLE_KEY",
    "KEY_ENCRYPTION_SECRET",
)


def test_settings_env_free_import_succeeds(monkeypatch):
    """Settings(_env_file=None) must instantiate with zero env vars."""
    for key in ENV_KEYS_TO_CLEAR:
        monkeypatch.delenv(key, raising=False)

    s = Settings(_env_file=None)
    assert s.database_url == "sqlite:///data/agent.db"
    assert s.groq_api_key is None
    assert s.twilio_account_sid is None
    assert s.twilio_auth_token is None
    assert s.twilio_phone_number is None
    assert s.user_whatsapp_number is None
    assert s.use_pgvector is False
    assert s.db_use_nullpool is False
    assert s.testing is False
    assert s.groq_daily_token_limit == 200_000
    assert s.tokens_per_review_est == 900
    assert s.max_daily_ai_reviews_per_user == 20
    assert s.shift_unused_quota_to_evening is False
    assert s.app_base_url == "http://localhost:8000"
    assert s.admin_emails == []


def test_whatsapp_properties_safe_when_none_or_empty():
    s = Settings(_env_file=None, twilio_phone_number=None, user_whatsapp_number=None)
    assert s.whatsapp_from == ""
    assert s.whatsapp_to == ""

    s_empty = Settings(_env_file=None, twilio_phone_number="   ", user_whatsapp_number="")
    assert s_empty.whatsapp_from == ""
    assert s_empty.whatsapp_to == ""

    s_valid = Settings(
        _env_file=None,
        twilio_phone_number="+14155238886",
        user_whatsapp_number="whatsapp:+919999999999",
    )
    assert s_valid.whatsapp_from == "whatsapp:+14155238886"
    assert s_valid.whatsapp_to == "whatsapp:+919999999999"


def test_admin_emails_normalized_to_lowercase_list():
    s = Settings(_env_file=None, admin_emails=" Alice@Example.com , BOB@example.org , ")
    assert s.admin_emails == ["alice@example.com", "bob@example.org"]

    s_list = Settings(_env_file=None, admin_emails=["Admin@Test.COM", ""])
    assert s_list.admin_emails == ["admin@test.com"]


def test_use_pgvector_and_nullpool_flags_from_env(monkeypatch):
    monkeypatch.setenv("USE_PGVECTOR", "true")
    monkeypatch.setenv("DB_USE_NULLPOOL", "1")
    monkeypatch.setenv("TESTING", "true")

    s = Settings(_env_file=None)
    assert s.use_pgvector is True
    assert s.db_use_nullpool is True
    assert s.testing is True


def test_log_loaded_settings_never_logs_secrets(caplog):
    secrets = (
        "gsk_super_secret_groq_value",
        "srv_super_secret_role_key",
        "fernet_super_secret_master_key",
        "em_super_secret_api_key",
        "gh_super_secret_dispatch_token",
    )
    with caplog.at_level(logging.INFO, logger="config.settings"):
        Settings(
            _env_file=None,
            groq_api_key=secrets[0],
            supabase_service_role_key=secrets[1],
            key_encryption_secret=secrets[2],
            email_api_key=secrets[3],
            github_dispatch_token=secrets[4],
        )

    for sec in secrets:
        assert sec not in caplog.text


def test_jd_matcher_without_groq_api_key_returns_unscored(monkeypatch):
    import tools.jd_matcher as jm

    monkeypatch.setattr(jm.settings, "groq_api_key", None)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("ChatGroq must not be constructed when groq_api_key is None")

    monkeypatch.setattr(jm, "ChatGroq", fail_if_called)

    long_desc = "Build Python backend services and PostgreSQL pipelines. " * 15
    result = jm.match_resume_to_job("Python developer", long_desc)
    assert result["score"] is None
    assert result["key_matches"] == []
    assert "GROQ_API_KEY" in result["reasoning"]


def test_whatsapp_handler_guards_missing_credentials(monkeypatch):
    import tools.whatsapp_handler as wh

    monkeypatch.setattr(wh, "Client", lambda sid, tok: (sid, tok))
    monkeypatch.setattr(wh.settings, "twilio_account_sid", None)
    monkeypatch.setattr(wh.settings, "twilio_auth_token", None)

    with pytest.raises(ValueError, match="TWILIO_ACCOUNT_SID"):
        wh._get_twilio_client()

    monkeypatch.setattr(wh, "Client", None)
    with pytest.raises(ImportError, match="Twilio SDK"):
        wh._get_twilio_client()
