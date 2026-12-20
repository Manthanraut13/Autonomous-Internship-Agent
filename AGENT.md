# AGENT.md — Autonomous Internship Agent

Operational specification, role guidelines, and honest project status.

> Note: this file enforces strict honesty — never claim behavior, metrics,
> phase completion, or test-coverage percentages that were not directly measured.

## What this project is

The repository is executing the **v3 Multi-User Upgrade** (`Multi_User_Upgrade_Plan.md`)
to evolve from a single-user v2 pipeline into a multi-user, company-first
internship discovery and matching platform hosted on free-tier infrastructure
(Render web API + SPA, Supabase Postgres + Auth, GitHub Actions workers).

- **Current Phase (Phases 0–7 Complete — Ready for Beta Launch)**:
  All 7 phases of `Multi_User_Upgrade_Plan.md` are implemented and verified:
  - **Phase 0**: Database pooling (`pool_size=3, max_overflow=2`, `:6543`
    pooler compatibility), SQLAlchemy 2.0 `DeclarativeBase`, Alembic baseline,
    split `requirements-*.txt`, `USE_PGVECTOR` flag, and `scripts/load_test.py`.
  - **Phase 1**: 16-table multi-user schema + Supabase RLS policies, Supabase
    JWT verification (`auth/`), atomic invite-code redemption, and v2-to-v3
    migration scripts.
  - **Phase 2**: Hardened PII-stripping resume parser (`tools/resume_parser.py`),
    `SourceAdapter` contract (`sources/`), and the decoupled 5-stage pipeline
    (`INGEST` → `ENRICH` → `MATCH` → `REVIEW` → `NOTIFY` + `retention`).
  - **Phase 3**: All 8 modular FastAPI routers (`routers/`), hardened PDF
    upload endpoint, Google OAuth + invite gate (`LoginPage.tsx`), 8-step
    onboarding wizard (`OnboardingWizard.tsx`), Glacial Precision cold-light
    shell (`Layout.tsx`, `NotificationDrawer.tsx`, `PrivacyPage.tsx`),
    `MatchesInboxPage.tsx` + `MatchDetailDrawer.tsx`, 6-column Kanban
    `TrackerPage.tsx`, and settings pages (`PreferencesPage.tsx`,
    `ProfilePage.tsx`, `AccountPage.tsx`).
  - **Phase 4**: Polite HTTP client (`sources/http_client.py`), all 10
    `SourceAdapter` implementations, ATS auto-detector (`sources/detector.py`),
    CSV seed importer (`scripts/import_companies.py`), source/company circuit
    breakers (`sources/health.py`), `POST /api/companies/suggest`, and
    `/sources` (`SourcesPage.tsx`).
  - **Phase 5**: Dynamic quota & 80% shared token budget governor
    (`pipeline/quota.py`), model-rotation & BYO-key-aware `pipeline/review.py`,
    transactional digest mailer (`tools/digest_mailer.py`), idempotent
    `in_app` + `email` `pipeline/notify.py`, `routers/usage.py` (`/api/usage`,
    `/api/keys/groq`), and `/usage` (`UsagePage.tsx`).
  - **Phase 6**: Watchdog alerts (`pipeline/watchdog.py`, `watchdog.yml`),
    role-gated `routers/admin.py` (`/api/admin/*`), and `AdminPage.tsx`.
  - **Phase 7**: Defensive HTTP security headers (`main.py`), BYO key rate
    limiting (`routers/usage.py`), nightly backup export & verified restore
    (`scripts/backup_export.py`, `backup.yml`), and failure-drill/fuzzing
    tests (`tests/test_phase7_hardening.py`).
- Architecture and roadmap: `Multi_User_Upgrade_Plan.md`
- Usage and setup: `README.md`
- Pipeline detail: `DOCUMENTATION.md`

## Skill Roles (§17)

Work across the upgrade maps to four primary engineering roles:

1. **Data Engineer** — Schema design, Alembic migrations, 5-stage pipeline
   (`INGEST` → `ENRICH` → `MATCH` → `REVIEW` → `NOTIFY`), query planner,
   deduplication, retention jobs, and company-first source adapters.
2. **Security Engineer** — Supabase Auth JWT verification, RBAC, Postgres Row-Level
   Security (RLS) policies, cross-user isolation tests, server-side invite-code
   enforcement, PDF validation & immediate deletion, PII stripping before LLM
   calls, Fernet BYO-key encryption, and secret/PII log redaction.
3. **UX/Frontend Designer** — React Router multi-user dashboard, 8-step onboarding
   wizard, matches inbox, Kanban tracker, user settings, and admin console using
   the Glacial Precision cold-light palette (`Hanken Grotesk`, `#eef2f7` / `#dce6f0` /
   `#136299` / `#5b9bd5` / `#984623` / `#006b5c` / `#39a794`).
4. **SRE** — GitHub Actions cron & matrix orchestration, concurrency/timeouts,
   missed-run watchdog, Supabase DB size (500 MB cap / 350 MB alert) & egress
   monitoring, connection pooling (`pool_size=3, max_overflow=2`, `DB_USE_NULLPOOL`),
   nightly backups, and load/capacity benchmarking (`scripts/load_test.py`).

## Testing

- **Suite**: `tests/` (`pytest`), offline unit and integration tests.
- **Run**: `DATABASE_URL=sqlite:///:memory: TESTING=1 python -m pytest tests/ -v`
- **Target (§14)**: **80% backend test coverage** across new v3 modules (never
  claim a coverage percentage unless measured with `pytest --cov`).
- **Currently covered**:
  - v2 guardrails: India location guardrail, role/AI-family gates, LLM scoring
    gate (short/missing JD → `score=None`), whole-word tech keyword pre-filter,
    Web Search provider chain, login rate limiter, CSV formula injection guard,
    pipeline-core smoke tests.
  - Phase 0 foundations: env-free `Settings(_env_file=None)`, `whatsapp_from` /
    `whatsapp_to` `None` safety, `admin_emails` normalization, `use_pgvector`
    flag, `db/database.py` pooler kwargs (`:6543` `prepare_threshold=None`,
    `NullPool` vs `(3, 2)`), lazy `TESTING=1` import safety, `init_db()` SQLite
    vs Postgres gating, Alembic SQLite `upgrade`/`check`/`downgrade` round-trip,
    and `scripts/load_test.py` 50-user capacity simulation.

## Multi-User, Security & Privacy Rules (§10 & §17)

- **User Scoping + RLS**: Every user-facing query MUST filter by the
  authenticated `current_user.id`, and Supabase Postgres Row-Level Security
  (RLS) policies enforce `auth.uid() = user_id` inside the database.
- **Invite Enforcement**: Google sign-in alone must never grant data access.
  Users without a redeemed invite stay `status='pending'` and are blocked
  server-side (`403`).
- **Resume Privacy & Upload Hardening**: Accept PDF only (`%PDF-` magic bytes,
  <=5 MB, page cap, parse timeout), process via `tempfile` and delete the PDF
  immediately in `finally:`. Strip contact details / PII (email, phone, address,
  social links) before any LLM call.
- **Secrets & Tokens**: Encrypt user BYO Groq keys at rest with Fernet
  (`KEY_ENCRYPTION_SECRET`), store only ciphertext + `last4`, and redact API
  keys/Bearer tokens/PII from logs. Never pass auth tokens in SSE `?token=`
  query parameters (use `Authorization: Bearer ...`).
- **`pgvector` Flag**: Keep `pgvector` gated by `USE_PGVECTOR` (`Settings.use_pgvector`,
  default `False`) until T0.2 confirms live Supabase `pgvector` support.

## Operating Rules for Agents & Contributors

- **Honesty**: Never claim behavior, metrics, or coverage that was not measured.
- **Verification**: Run the pytest suite before claiming any fix or phase is complete.
- **Code Quality**: Keep code cleanly commented and include explicit error
  handling on all external I/O, DB, and network seams.
- **Phase Delivery (§12 & §17)**: After every phase, update `README.md`, provide
  a plain-language explanation of what was built and verified, and write a
  step-by-step manual setup guide (following `Multi_User_Upgrade_Plan.md` §13)
  whenever an external dashboard or secret task is required.
- **Scoring Integrity**: Jobs without a real job description after enrichment
  must stay unscored (`match_score = NULL` / `ai_score = NULL`) — never let
  the LLM score a synthetic one-liner.
- **v2 Transition Guard**: Until Phase 2 `T2.8` retires `tools/pipeline_core.py`,
  preserve existing v2 pipeline-core tests and the strict v2 guardrails.
