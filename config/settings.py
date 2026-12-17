"""
config/settings.py
------------------
Pydantic BaseSettings class for loading and validating all environment
variables used by the Autonomous Internship Agent.

All settings are read from the .env file in the project root.
A @field_validator is used on DATABASE_URL to ensure it references a
supported database dialect (postgresql / sqlite for tests).

Usage:
    from config.settings import settings
    print(settings.groq_api_key)
"""

from __future__ import annotations

import logging
from typing import List, Optional, Union

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """
    Central settings object that reads values from the .env file.

    Environment variables are case-insensitive; pydantic-settings will
    match  OPENAI_API_KEY  ->  openai_api_key  automatically.

    Attributes:
        groq_api_key         : Secret key for Groq API calls.
        groq_model           : Model name, defaults to 'llama3-70b-8192'.
        langchain_tracing_v2 : Enable LangSmith tracing (true/false).
        langchain_api_key    : LangSmith API key.
        langchain_project    : LangSmith project name.
        langchain_endpoint   : LangSmith server URL.
        twilio_account_sid   : Twilio Account SID (starts with AC...).
        twilio_auth_token    : Twilio Auth Token.
        twilio_phone_number  : Twilio WhatsApp-enabled phone (E.164).
        user_whatsapp_number : Recipient WhatsApp number (E.164).
        sendgrid_api_key     : SendGrid API key for email delivery.
        sender_email         : Verified sender email address.
        recipient_email      : User email for daily summaries.
        database_url         : SQLAlchemy-style database URL (validated).
        match_score_threshold: Minimum score (0-100) to send approval.
        approval_timeout_hours: Hours before auto-reject on no reply.
        auto_reject_on_timeout: If True, reject jobs with no reply.
        job_sources          : List of job platforms to scrape.
        debug                : Enable verbose debug logging.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,   # GROQ_API_KEY == groq_api_key
        extra="ignore",         # silently ignore unknown env vars
    )

    # ------------------------------------------------------------------ #
    # Groq                                                                 #
    # ------------------------------------------------------------------ #
    groq_api_key: Optional[str] = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_daily_token_limit: int = 200_000
    tokens_per_review_est: int = 900
    max_daily_ai_reviews_per_user: int = 20
    shift_unused_quota_to_evening: bool = False

    # ------------------------------------------------------------------ #
    # Web Search source (Main portal #3) — provide ONE of these keys;    #
    # without either, the portal honestly returns nothing (logged).      #
    #   Google Programmable Search: free 100 queries/day                 #
    #     https://programmablesearchengine.google.com/ (API key + CX)    #
    #   Brave Search API: free 2,000 queries/month                       #
    #     https://brave.com/search/api/                                  #
    # ------------------------------------------------------------------ #
    google_cse_api_key: str = ""
    google_cse_cx: str = ""
    brave_search_api_key: str = ""

    # ------------------------------------------------------------------ #
    # LangSmith / LangChain tracing                                        #
    # ------------------------------------------------------------------ #
    langchain_tracing_v2: bool = False
    langchain_api_key: Optional[str] = None
    langchain_project: str = "internship-agent"
    langchain_endpoint: str = "https://api.smith.langchain.com"

    # ------------------------------------------------------------------ #
    # Twilio (WhatsApp — deprecated in v3, optional for v2 transition)    #
    # ------------------------------------------------------------------ #
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    twilio_phone_number: Optional[str] = None   # Twilio WhatsApp number (E.164)
    user_whatsapp_number: Optional[str] = None  # Recipient WhatsApp number (E.164)

    # ------------------------------------------------------------------ #
    # Email Delivery (Transactional v3 + Legacy Gmail / SMTP / SendGrid)   #
    # ------------------------------------------------------------------ #
    email_api_key: Optional[str] = None
    email_from_address: str = ""
    sendgrid_api_key: Optional[str] = None
    sender_email: str = ""               # set via env; no default (was placeholder)
    recipient_email: str = ""            # set via env; no default (was personal email)
    gmail_user: Optional[str] = None
    gmail_app_password: Optional[str] = None
    gmail_credentials_file: str = "credentials.json"
    gmail_token_file: str = "token.json"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587

    # ------------------------------------------------------------------ #
    # Database                                                             #
    # ------------------------------------------------------------------ #
    database_url: str = "sqlite:///data/agent.db"  # validated below by @field_validator
    db_use_nullpool: bool = False
    use_pgvector: bool = False  # Controlled by USE_PGVECTOR; stays False until T0.2 confirms Supabase pgvector

    # ------------------------------------------------------------------ #
    # Web, Supabase Auth & Multi-User Control Plane (§9.4)                 #
    # ------------------------------------------------------------------ #
    supabase_url: Optional[str] = None
    supabase_anon_key: Optional[str] = None
    supabase_jwt_secret: Optional[str] = None
    supabase_service_role_key: Optional[str] = None
    key_encryption_secret: Optional[str] = None
    github_dispatch_token: Optional[str] = None
    github_repo: Optional[str] = None
    admin_emails: Union[List[str], str] = ""
    app_base_url: str = "http://localhost:8000"

    # ------------------------------------------------------------------ #
    # Sources & Polite Fetching (v3)                                       #
    # ------------------------------------------------------------------ #
    adzuna_app_id: Optional[str] = None
    adzuna_api_key: Optional[str] = None
    user_agent_contact: str = ""

    # ------------------------------------------------------------------ #
    # Backups (v3)                                                         #
    # ------------------------------------------------------------------ #
    backup_repo: Optional[str] = None
    backup_repo_token: Optional[str] = None

    # ------------------------------------------------------------------ #
    # Agent behaviour                                                      #
    # ------------------------------------------------------------------ #
    match_score_threshold: int = 70
    approval_timeout_hours: int = 24
    auto_reject_on_timeout: bool = True

    # ------------------------------------------------------------------ #
    # Job sources  (stored in .env as a comma-separated string)           #
    # Declared as str here to prevent pydantic-settings from trying to   #
    # JSON-decode the value; the @field_validator converts it to a list. #
    # ------------------------------------------------------------------ #
    # Mirrors internship_sources_autonomous_agent.csv (26 portals, CSV order);
    # the registries in tools/job_api.py are the source of truth for fetching.
    job_sources: Union[List[str], str] = (
        "yc,startupjobs,websearch,wellfound,cutshort,linkedin,instahyre,hirist,naukri,"
        "hn,remoteok,remotive,himalayas,wwr,builtin,wttj,underdog,nodesk,"
        "remoterocketship,interndoor,jobsii,greenhouse,lever,ashby,workable,discovery"
    )

    # ------------------------------------------------------------------ #
    # Candidate Profile (env-only — never hardcode personal data here)    #
    # ------------------------------------------------------------------ #
    candidate_name: str = ""
    candidate_email: str = ""
    candidate_phone: str = ""
    candidate_github: str = ""
    candidate_linkedin: str = ""

    # ------------------------------------------------------------------ #
    # Dashboard Authentication  (Optional for CLI/Cron, Validated for Web) #
    # ------------------------------------------------------------------ #
    admin_username: Optional[str] = None
    admin_password: Optional[str] = None
    auth_secret_key: Optional[str] = None

    # ------------------------------------------------------------------ #
    # CORS Allowed Origins  (comma-separated; empty = same-origin only)    #
    # ------------------------------------------------------------------ #
    cors_allowed_origins: Union[List[str], str] = ""

    # ------------------------------------------------------------------ #
    # Debug & Testing flags                                                #
    # ------------------------------------------------------------------ #
    debug: bool = False
    testing: bool = False


    # ================================================================== #
    # Field Validators                                                     #
    # ================================================================== #

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, value: Optional[str]) -> str:
        """
        Ensure DATABASE_URL targets a supported dialect and normalize postgres:// to postgresql://.
        """
        if not value:
            return "sqlite:///data/agent.db"

        # Auto-convert legacy Render / Heroku postgres:// prefix
        if value.startswith("postgres://"):
            value = value.replace("postgres://", "postgresql://", 1)

        accepted_prefixes = (
            "postgresql://",
            "postgresql+psycopg://",
            "postgresql+psycopg2://",
            "sqlite://",
        )

        if not any(value.startswith(prefix) for prefix in accepted_prefixes):
            raise ValueError(
                f"DATABASE_URL must start with one of {accepted_prefixes}.\n"
                f"  Current value  : '{value}'\n"
                f"  Example (valid): 'postgresql://user:password@localhost:5432/internship_agent'\n"
                f"  Check your .env file and ensure DATABASE_URL is correct."
            )

        logger.debug("DATABASE_URL validated successfully.")
        return value

    @field_validator("job_sources", mode="before")
    @classmethod
    def parse_job_sources(cls, value) -> List[str]:
        """
        Accept job_sources either as a Python list or as a
        comma-separated string coming straight from the .env file.

        Args:
            value: Raw value - either List[str] or a comma-separated str.

        Returns:
            List[str]: Cleaned list of source names (lowercase, stripped).

        Examples:
            >>> parse_job_sources("indeed,linkedin , internship.com")
            ['indeed', 'linkedin', 'internship.com']

            >>> parse_job_sources(["Indeed", "LinkedIn"])
            ['indeed', 'linkedin']
        """
        if isinstance(value, str):
            return [s.strip().lower() for s in value.split(",") if s.strip()]
        # Already a list (e.g., when set programmatically in tests)
        return [str(s).strip().lower() for s in value]

    @field_validator("match_score_threshold", mode="before")
    @classmethod
    def validate_threshold(cls, value) -> int:
        """
        Ensure match_score_threshold is between 0 and 100 inclusive.

        Args:
            value: Raw threshold value from environment.

        Returns:
            int: Validated threshold.

        Raises:
            ValueError: If value is outside the range [0, 100].

        Examples:
            >>> validate_threshold(70)
            70

            >>> validate_threshold(150)
            # raises ValueError
        """
        value = int(value)
        if not (0 <= value <= 100):
            raise ValueError(
                f"MATCH_SCORE_THRESHOLD must be between 0 and 100 inclusive. "
                f"Got: {value}"
            )
        return value

    @field_validator("approval_timeout_hours", mode="before")
    @classmethod
    def validate_timeout(cls, value) -> int:
        """
        Ensure approval_timeout_hours is a positive integer (>= 1).

        Args:
            value: Raw timeout value from environment.

        Returns:
            int: Validated timeout hours.

        Raises:
            ValueError: If value is less than 1.

        Examples:
            >>> validate_timeout(24)
            24

            >>> validate_timeout(0)
            # raises ValueError
        """
        value = int(value)
        if value < 1:
            raise ValueError(
                f"APPROVAL_TIMEOUT_HOURS must be >= 1. Got: {value}"
            )
        return value

    # ================================================================== #
    # Security Validators (vuln-0001, vuln-0002)                          #
    # ================================================================== #

    @field_validator("auth_secret_key", mode="before")
    @classmethod
    def validate_auth_secret_key(cls, value: Optional[str]) -> Optional[str]:
        """Validate and enforce strong auth secret key when provided."""
        if value is None or not str(value).strip():
            return None
        value = str(value).strip()
        compromised_defaults = {
            "agent-secure-auth-secret-key-change-in-production",
            "change_this_to_a_random_32_char_secret_key",
        }
        if value in compromised_defaults:
            raise ValueError(
                "AUTH_SECRET_KEY is set to a known insecure default. "
                "Generate a strong random value: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        if len(value) < 32:
            raise ValueError(
                f"AUTH_SECRET_KEY must be at least 32 characters for HMAC-SHA256 security. "
                f"Current length: {len(value)}"
            )
        return value

    @field_validator("admin_password", mode="before")
    @classmethod
    def validate_admin_password(cls, value: Optional[str]) -> Optional[str]:
        """Enforce strong admin password (≥8 chars, mixed case + digit) when provided."""
        if value is None or not str(value).strip():
            return None
        value = str(value).strip()
        weak_passwords = {"admin123", "password", "admin", "123456", "admin1234", "qwerty"}
        if value.lower() in weak_passwords:
            raise ValueError(
                "ADMIN_PASSWORD is set to a known weak password. "
                "Choose a strong, unique password (≥8 characters)."
            )
        if len(value) < 8:
            raise ValueError(
                f"ADMIN_PASSWORD must be at least 8 characters. Current length: {len(value)}"
            )
        has_upper = any(c.isupper() for c in value)
        has_lower = any(c.islower() for c in value)
        has_digit = any(c.isdigit() for c in value)
        if not (has_upper and has_lower and has_digit):
            raise ValueError(
                "ADMIN_PASSWORD must contain at least one uppercase letter, "
                "one lowercase letter, and one digit."
            )
        return value

    @field_validator("admin_username", mode="before")
    @classmethod
    def validate_admin_username(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not str(value).strip():
            return None
        return str(value).strip()


    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value) -> List[str]:
        """Parse comma-separated CORS origins into a list."""
        if isinstance(value, list):
            return [s.strip() for s in value if s.strip()]
        if isinstance(value, str) and value.strip():
            return [s.strip() for s in value.split(",") if s.strip()]
        return []

    @field_validator("admin_emails", mode="before")
    @classmethod
    def parse_admin_emails(cls, value) -> List[str]:
        """Parse comma-separated or list admin emails into normalized lowercase addresses."""
        if value is None:
            return []
        if isinstance(value, list):
            return [str(s).strip().lower() for s in value if str(s).strip()]
        if isinstance(value, str) and value.strip():
            return [s.strip().lower() for s in value.split(",") if s.strip()]
        return []

    # ================================================================== #
    # Model-level validator (runs after all fields are set)               #
    # ================================================================== #

    @model_validator(mode="after")
    def log_loaded_settings(self) -> "Settings":
        """
        Log a confirmation message (without leaking secrets) once all
        fields have been loaded and validated successfully.

        Returns:
            Settings: Self (required by Pydantic model_validator).
        """
        logger.info(
            "Settings loaded successfully:\n"
            f"  groq_model                   = {self.groq_model}\n"
            f"  groq_daily_token_limit       = {self.groq_daily_token_limit}\n"
            f"  tokens_per_review_est        = {self.tokens_per_review_est}\n"
            f"  max_daily_ai_reviews_per_user= {self.max_daily_ai_reviews_per_user}\n"
            f"  use_pgvector                 = {self.use_pgvector}\n"
            f"  db_use_nullpool              = {self.db_use_nullpool}\n"
            f"  app_base_url                 = {self.app_base_url}\n"
            f"  langchain_tracing_v2         = {self.langchain_tracing_v2}\n"
            f"  langchain_project            = {self.langchain_project}\n"
            f"  match_score_threshold        = {self.match_score_threshold}\n"
            f"  testing                      = {self.testing}\n"
            f"  debug                        = {self.debug}"
        )
        return self

    # ================================================================== #
    # Convenience properties                                               #
    # ================================================================== #

    @property
    def is_debug(self) -> bool:
        """Return True when debug mode is active."""
        return self.debug

    @property
    def whatsapp_from(self) -> str:
        """
        Return the Twilio sender address in the format required by the
        Twilio WhatsApp API: 'whatsapp:+1xxxxxxxxxx', or '' if unset.

        Returns:
            str: Properly prefixed Twilio WhatsApp sender number, or empty string.
        """
        number = (self.twilio_phone_number or "").strip()
        if not number:
            return ""
        if not number.startswith("whatsapp:"):
            return f"whatsapp:{number}"
        return number

    @property
    def whatsapp_to(self) -> str:
        """
        Return the recipient WhatsApp address in Twilio format:
        'whatsapp:+91xxxxxxxxxx', or '' if unset.

        Returns:
            str: Properly prefixed recipient WhatsApp number, or empty string.
        """
        number = (self.user_whatsapp_number or "").strip()
        if not number:
            return ""
        if not number.startswith("whatsapp:"):
            return f"whatsapp:{number}"
        return number


# --------------------------------------------------------------------------- #
# Singleton – import and use anywhere in the project                          #
#                                                                             #
#   from config.settings import settings                                      #
#   print(settings.groq_model)            # llama3-70b-8192                  #
#   print(settings.whatsapp_from)         # whatsapp:+19383003509            #
# --------------------------------------------------------------------------- #
settings = Settings()
