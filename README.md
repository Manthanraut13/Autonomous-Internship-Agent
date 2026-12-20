# Autonomous Internship Agent

An autonomous internship sourcing, matching, and application-tracking platform built with **FastAPI**, **SQLAlchemy 2.0**, **Alembic**, **Groq LLMs**, **Supabase Auth/Postgres**, and **React 19 + TypeScript + Vite**.

> **Upgrade Status — v3 Multi-User Upgrade Complete (Phases 0–7):**  
> This repository has completed all 7 phases of [`Multi_User_Upgrade_Plan.md`](Multi_User_Upgrade_Plan.md): 16 multi-user tables + RLS, Supabase JWT auth + atomic invites, hardened PII-stripping resume parser, `SourceAdapter` contract with all 10 company-first ATS/JSON-LD/aggregator/feed adapters, ATS auto-detector, circuit-breaker health tracking, decoupled 5-stage pipeline (`INGEST` → `ENRICH` → `MATCH` → `REVIEW` → `NOTIFY` + `retention`) with dynamic AI quota, 80% budget governor, BYO Groq key encryption, idempotent email + in-app digests, watchdog alerts, nightly backup export/restore, all 10 modular FastAPI routers (with defensive security headers & rate limiting), and the Glacial Precision React 19 UI (`/sources`, `/usage`, `/admin`).

---

## Table of Contents

- [Phase 0 Plain-Language Summary](#phase-0-plain-language-summary)
- [Phase 1 Plain-Language Summary](#phase-1-plain-language-summary)
- [Phase 2 Plain-Language Summary](#phase-2-plain-language-summary)
- [Phase 3 Plain-Language Summary](#phase-3-plain-language-summary)
- [Phase 4 Plain-Language Summary](#phase-4-plain-language-summary)
- [Phase 5 Plain-Language Summary](#phase-5-plain-language-summary)
- [Phase 6 Plain-Language Summary](#phase-6-plain-language-summary)
- [Phase 7 Plain-Language Summary](#phase-7-plain-language-summary)
- [System Architecture](#system-architecture)
- [Technical Stack](#technical-stack)
- [Repository Structure](#repository-structure)
- [Quick Start Guide](#quick-start-guide)
- [Offline Verification Commands](#offline-verification-commands)
- [Database Migrations (Alembic)](#database-migrations-alembic)
- [Capacity & Cost Benchmark (`scripts/load_test.py`)](#capacity--cost-benchmark-scriptsload_testpy)
- [Environment Configuration](#environment-configuration)
- [Manual External Verification Checklist](#manual-external-verification-checklist)
- [Production Deployment](#production-deployment)
- [Phase 3 Backend API Reference](#phase-3-backend-api-reference)
- [License & Author](#license--author)

---

## Phase 0 Plain-Language Summary

Before building multi-user accounts and new job sources in Phases 1–7, Phase 0 prepares the foundation so the app does not hit free-tier memory, database-connection, or token limits:

1. **Cleaner, safer database connections (`db/database.py`, `db/models.py`)**: Upgraded to SQLAlchemy 2.0 `DeclarativeBase`, added a small web connection pool (`pool_size=3, max_overflow=2`) so Render won't exhaust Supabase free connections, disabled prepared statements on Supabase's `:6543` transaction pooler, removed IPv6 fallback loops, and made importing `db.database` safe offline (`TESTING=1`) without opening network sockets at import time.
2. **Split Python dependencies (`requirements-web.txt`, `requirements-worker.txt`, `requirements-dev.txt`)**: Separated the slim web API runtime (for Render's 512 MB RAM limit) from the GitHub Actions worker runtime and local test tools, and guarded `APScheduler` / `Twilio` / missing `GROQ_API_KEY` so the web server and tests boot cleanly without unused legacy secrets.
3. **Database migration tracking (`alembic/`)**: Added Alembic with baseline revision `0001_baseline_v2` matching the existing `jobs` and `pipeline_runs` tables, and restricted `Base.metadata.create_all()` to SQLite only so PostgreSQL is always managed safely through migrations.
4. **Decoupled config & `USE_PGVECTOR` flag (`config/settings.py`, `.env.example`)**: Made legacy v2 keys optional, added the v3 multi-user config fields (`SUPABASE_*`, `KEY_ENCRYPTION_SECRET`, `GROQ_DAILY_TOKEN_LIMIT`, `USE_PGVECTOR`, etc.), and grouped `.env.example` clearly.
5. **50-user load & cost simulator (`scripts/load_test.py`)**: Built a deterministic benchmark verifying that 50 users fit inside Groq's 200K tokens/day limit (dynamic quota `K=3` reviews/user/day with a 20% reserve), Supabase's 500 MB storage cap (~250 MB projected at 30 days), and 5 GB/month egress.

---

## Phase 1 Plain-Language Summary

Phase 1 transforms the backend from a single-user app into a secure multi-user foundation:

1. **16-table multi-user database & migrations (`db/models.py`, `alembic/versions/0002_multi_user_schema.py`)**: Replaced the 2 single-user tables with 16 multi-user tables (`users`, `invite_codes`, `user_profiles`, `user_preferences`, `sources`, `companies`, `jobs`, `job_facts`, `user_job_matches`, `llm_usage`, `user_api_keys`, `pipeline_runs`, `pipeline_events`, `notifications`, `audit_log`, `company_suggestions`) and seeded the initial `sources` registry.
2. **Row-Level Security (`alembic/versions/0003_supabase_rls_policies.py`, `tests/fixtures/postgres_supabase_shim.sql`)**: Enabled Supabase RLS across all 16 tables on PostgreSQL so each user can only read/write their own data, `user_api_keys` cannot be read via PostgREST, and admin/system tables are restricted to the server role.
3. **Supabase Google OAuth JWT auth & RBAC (`auth/supabase_jwt.py`, `auth/dependencies.py`)**: Replaced custom HMAC login and `?token=` URL auth with standard `Authorization: Bearer <jwt>` verification, auto-provisioning new users as `pending`, promoting admins only when `email_verified=True` and allowlisted in `ADMIN_EMAILS`, and checking DB roles on every admin call.
4. **Atomic invite gate (`routers/auth_invites.py`, `tools/auth_guard.py`)**: Added `GET /api/me` and rate-limited `POST /api/invites/redeem` with atomic SQL `UPDATE ... RETURNING` so concurrent redemptions cannot exceed `max_uses`.
5. **Encryption & secret redaction (`tools/crypto.py`, `tools/log_filter.py`)**: Added Fernet encryption for BYO API keys and a logging filter that scrubs Groq keys, Bearer tokens, JWTs, and Fernet tokens from logs.
6. **Clean v3 web shell & v2→v3 migration (`main.py`, `routers/health.py`, `render.yaml`, `scripts/export_v2_backup.py`, `scripts/migrate_v2_to_v3.py`)**: Removed `APScheduler`, HMAC login, and local resume persistence; added `/api/health` + `/health`, `PUT/PATCH/DELETE` CORS, SPA catch-all routing, and v2-to-v3 backup/migration scripts.

### Phase 1 Manual Setup (Supabase Auth, RLS & Alembic)
1. In **Supabase Auth**, enable Google OAuth and add your `APP_BASE_URL` redirect URLs.
2. Copy `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, and `SUPABASE_SERVICE_ROLE_KEY` into Render/local `.env`.
3. Generate `KEY_ENCRYPTION_SECRET` with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
4. On an existing v2 Postgres DB, run `python scripts/export_v2_backup.py`, `alembic stamp 0001_baseline_v2`, `alembic upgrade head`, sign in once as User 1, and run `python scripts/migrate_v2_to_v3.py --user-email <your-email>`.

---

## Phase 2 Plain-Language Summary

Phase 2 replaces the legacy single-user pipeline (`tools/pipeline_core.py`, `run_scheduler.py`) with a decoupled, multi-user 5-stage worker pipeline:

1. **Hardened, domain-agnostic resume parser (`tools/resume_parser.py`)**: Enforces `<=5 MB`, `%PDF-` header, `<=10` pages, and a 10s parse timeout; strips PII (emails, phones, URLs, addresses) before any LLM call; computes SHA-256 `resume_hash`; and builds a compact `~350`-token `profile_digest` across engineering, AI/data, design, product, marketing, and finance.
2. **Modular `SourceAdapter` contract & fair query planner (`sources/base.py`, `sources/registry.py`, `pipeline/query_planner.py`)**: Aggregates active users' preferences with round-robin fairness, skips `down`/disabled sources, and rotates through up to 600 verified companies (watchlisted first).
3. **5-stage pipeline (`pipeline/`)**:
   - **Stage 1 (`ingest.py`)**: Concurrent fetches, filter-before-store, <=6,000-char description trimming, and deduplicated `jobs` upserts preferring direct ATS apply links.
   - **Stage 2 (`enrich.py`, `job_extractor.py`, `tools/semantic_matcher.py`)**: Extracts rules-first `job_facts` and 384-dim embeddings (`fastembed` in worker) only for un-enriched jobs/profiles.
   - **Stage 3 (`match.py`, `quick_matcher.py`)**: Per-user hard filters and deterministic 0-token `quick_score` upserting top 40 matches per user.
   - **Stage 4 (`review.py`, `config/prompts.py`, `tools/jd_matcher.py`)**: Cache-friendly 100-point domain-agnostic rubric with `<45` level-mismatch cap, BYO key support, and `llm_usage` tracking.
   - **Stage 5 (`notify.py`, `retention.py`)**: Idempotent digest notification records (`user_id:run_id:email_digest`), 20m/35m wall-clock budget, and 30d/14d/7d retention cleanup.
4. **CLI & GitHub Actions (`run_pipeline.py`, `.github/workflows/cron_pipeline.yml`)**: Stage-based CLI + 3-job workflow (`prepare-run` → matrix `ingest` → `match-and-notify` with `fastembed` cache).

---

## Phase 3 Plain-Language Summary

Phase 3 delivers the complete multi-user backend APIs and the Glacial Precision React frontend:

1. **User-Scoped Backend Routers (`routers/` & `main.py`)**: Mounted 6 new routers (`profile`, `preferences`, `sources_companies`, `matches`, `notifications`, `account`) alongside `health` and `auth_invites` before the SPA catch-all. All user endpoints enforce `require_active_user` and strict `current_user.id` row isolation, returning `404` on cross-user access.
2. **Hardened Resume Upload Endpoint (`POST /api/profile/resume`)**: Streams uploads to a temporary file deleted unconditionally in `finally:`, validates `%PDF-` / `<= 5 MB` / `<= 10 pages` / `10s` timeout, strips contact PII, optionally refines structure via a single `httpx` Groq REST call respecting the 20% daily token reserve, and falls back cleanly to rule-based extraction.
3. **Sign-In Gate & 8-Step Onboarding Wizard (`LoginPage.tsx`, `OnboardingWizard.tsx`)**: Google OAuth via Supabase + invite code redemption gate, followed by a resumable, skippable 8-step wizard (`Welcome & Privacy`, `Upload Resume`, `Profile Review`, `Job Interests`, `Work Mode & Locations`, `Sources & Watchlist`, `Match Filters`, `Review & Activate`).
4. **Glacial Precision Cold-Light Shell (`Layout.tsx`, `NotificationDrawer.tsx`, `PrivacyPage.tsx`)**: Responsive 220px desktop sidebar, 68px tablet rail, `<=640px` mobile drawer + bottom bar, live IST next-run countdown, slide-over notifications drawer, and plain-language `/privacy` notice.
5. **Matches Inbox, Detail Drawer & Kanban Tracker (`MatchesInboxPage.tsx`, `MatchDetailDrawer.tsx`, `TrackerPage.tsx`)**: Score-sorted inbox with filters, Quick vs. AI score badges, digest click-tracking (`?ref=digest&nid=<id>`), and a 6-column Kanban tracker (`Saved`, `Applied`, `Interviewing`, `Offer`, `Rejected`, `Archived`) supporting drag-and-drop (`@dnd-kit/core`) and an accessible status dropdown.
6. **Settings Pages & Clean Router (`PreferencesPage.tsx`, `ProfilePage.tsx`, `AccountPage.tsx`, `PlaceholderPage.tsx`, `App.tsx`)**: Full preference editing with `"What does this do?"` tooltips, profile editing and PDF re-upload with explicit overwrite and zero-PDF-retention disclosures, agent pause/resume, JSON data export (`never` exporting private API keys), permanent account deletion modal, clean Phase 5–6 placeholders (`/usage`, `/admin/*`), and a `<150`-line `App.tsx` with all legacy monolith code and personal PII retired.

---

## Phase 4 Plain-Language Summary

Phase 4 replaces legacy board scraping with polite, company-first job sourcing, automated ATS detection, and health circuit breakers:

1. **Polite HTTP Client (`sources/http_client.py`)**: Enforces a descriptive `User-Agent`, per-host rate limiting (`<= 1 req/sec`), `ETag`/`If-Modified-Since` conditional caching, `429`/`5xx`-only exponential backoff retries, and `robots.txt` compliance for HTML/JSON-LD career pages.
2. **All 10 Source Adapters (`sources/ats_adapters.py`, `sources/jsonld_adapter.py`, `sources/aggregators.py`, `sources/curated_feeds.py`, `sources/registry.py`)**: Dedicated adapters for Greenhouse (HTML unescaping), Lever (epoch-ms timestamps), Ashby, SmartRecruiters (`totalFound: 0` handling + early-career detail fetch), Recruitee (DNS error isolation), Schema.org `JobPosting` JSON-LD career pages, Adzuna, Remotive, Himalayas, and RSS/Atom/Markdown curated feeds.
3. **ATS Auto-Detector & CSV Importer (`sources/detector.py`, `scripts/import_companies.py`)**: Scans career pages for ATS embeds, probes the live ATS endpoint to reject false positives, falls back to JSON-LD `JobPosting`, blocks consumer job boards, and imports seed CSVs (`name, careers_url, region, industry`).
4. **Source & Company Health Circuit Breakers (`sources/health.py`, `pipeline/ingest.py`)**: Marks a source `down` after 3 consecutive failures (with `probe_down_sources()` recovery), marks a company `broken` after 3 consecutive failures, and isolates per-adapter errors so one failing source never fails a run.
5. **User Suggestions & Sources UI (`routers/sources_companies.py`, `frontend/src/pages/SourcesPage.tsx`)**: `POST /api/companies/suggest` (5/day limit, instant auto-approval for verified ATS/JSON-LD, duplicate detection, or admin queue) wired to the new `/sources` dashboard page with health badges, follow/mute controls, and `"Visit careers page"` fallback links.

---

## Phase 5 Plain-Language Summary

Phase 5 adds the AI Review budget governor, BYO Groq API key flow, and transactional email + in-app digest notifications:

1. **Dynamic Quota & 80% Token Budget Governor (`pipeline/quota.py`, `pipeline/review.py`)**: Computes each user's daily AI review allowance dynamically from remaining shared tokens and active users, stops shared-key reviews at 80% of `GROQ_DAILY_TOKEN_LIMIT` (preserving a 20% reserve), rotates across Groq models with remaining budget, and lets BYO-key users bypass the shared pool.
2. **BYO Groq Key API & Usage Page (`routers/usage.py`, `frontend/src/pages/UsagePage.tsx`)**: `GET /api/usage`, `PUT /api/keys/groq` (live-tested against Groq, Fernet-encrypted at rest, only `last4` stored/returned), and `DELETE /api/keys/groq`, wired to `/usage` with an inline Groq Console setup guide.
3. **Idempotent Digest Mailer & In-App Inbox (`tools/digest_mailer.py`, `pipeline/notify.py`)**: Sends HTML/text digests via Resend, SendGrid, or Gmail SMTP with `?ref=digest&nid=<id>` click-tracking links and creates idempotent `in_app` + `email` `Notification` rows so retries never double-send.

---

## Phase 6 Plain-Language Summary

Phase 6 delivers the role-gated Admin Console, operational analytics, and automated SRE watchdog alerts:

1. **Watchdog & Alerting (`pipeline/watchdog.py`, `.github/workflows/watchdog.yml`)**: Checks daily for missed pipeline runs (`> 26h` since last success), `down` sources, `>= 80%` shared Groq token usage, and Postgres DB size `>= 350 MB`, emailing `ADMIN_EMAILS` and logging to `audit_log`.
2. **Role-Gated Admin API (`routers/admin.py`)**: Exposes `/api/admin/overview`, `/users`, `/invites`, `/sources`, `/companies` (CSV import, re-detect, suggestions review), `/runs` (with JSON/SSE `/events` and GitHub workflow dispatch `/trigger`), `/llm-usage`, `/infra`, and `/audit` behind `require_admin`.
3. **Admin Console UI (`frontend/src/pages/AdminPage.tsx`)**: Tabbed Glacial Precision admin console for Overview KPIs, User moderation, Invite generation, Source/Company operations, Pipeline run logs, LLM & Infra health, and Audit logs.

---

## Phase 7 Plain-Language Summary

Phase 7 hardens the platform for invite-only beta launch:

1. **Defensive Security Headers & Rate Limiting (`main.py`, `routers/usage.py`, `routers/profile.py`, `routers/auth_invites.py`)**: Adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin` middleware alongside sliding-window rate limiters on invite redemption, resume uploads, and BYO Groq key verification.
2. **Nightly Backup Export & Verified Restore (`scripts/backup_export.py`, `.github/workflows/backup.yml`)**: Exports core multi-user tables nightly (never exporting `user_api_keys` secrets) with an idempotent `restore_backup_json()` verified by round-trip tests.
3. **Failure Drills & Fuzzing Suite (`tests/test_phase7_hardening.py`)**: Verifies cross-user isolation, upload fuzzing (bad magic bytes, empty/corrupt PDFs), rate-limit `429`s, and graceful degradation when Groq or the email provider is down.

---

## System Architecture

- **Render Free Web Service (`main.py`, `requirements-web.txt`)**: Thin FastAPI 3.0 API serving the 8 modular routers and compiled React SPA (`<512 MB` RAM).
- **Supabase Free (PostgreSQL + Auth)**: System of record with Row-Level Security (RLS) across 16 tables, optional `pgvector`, and Google OAuth JWT issuance.
- **GitHub Actions Worker (`run_pipeline.py`, `.github/workflows/cron_pipeline.yml`)**: Scheduled 5-stage pipeline (`INGEST` → `ENRICH` → `MATCH` → `REVIEW` → `NOTIFY` + `retention`) running twice daily (`03:30` & `15:30` UTC / `9:00 AM` & `9:00 PM` IST).

---

## Technical Stack

| Layer | Technologies |
|---|---|
| **Backend Core** | Python 3.11 / 3.13, FastAPI 3.0, Uvicorn, Pydantic v2, Pydantic Settings |
| **Database & Migrations** | PostgreSQL (`pgvector`, Supabase Pooler `:6543` / `:5432`), SQLite (local/tests), SQLAlchemy 2.0, Alembic, `psycopg` v3 |
| **AI Inference** | Groq API (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.6-27b`), `httpx` REST (web resume structuring), LangChain Groq + `fastembed` (worker) |
| **Frontend UI** | React 19, TypeScript (`verbatimModuleSyntax`, `erasableSyntaxOnly`), React Router, `@dnd-kit/core`, Tailwind CSS v4, Vite 8, `lucide-react`, Glacial Precision Design System (`Hanken Grotesk`) |
| **Document & Scraping** | PyMuPDF (`fitz`), BeautifulSoup4, `lxml`, `httpx`, `requests` |
| **CI/CD & Testing** | GitHub Actions (`tests.yml`, `cron_pipeline.yml`), Render (`render.yaml`), `pytest`, `vitest`, `@testing-library/react`, `oxlint`, `@playwright/test` |

---

## Repository Structure

```
Autonomous-Internship-Agent/
├── .github/workflows/
│   ├── cron_pipeline.yml               # Scheduled 9 AM / 9 PM IST worker pipeline
│   └── tests.yml                       # Offline pytest CI suite
├── alembic/
│   ├── versions/
│   │   ├── 0001_baseline_v2.py         # Baseline v2 schema
│   │   ├── 0002_multi_user_schema.py   # 16-table v3 multi-user schema + sources seed
│   │   └── 0003_supabase_rls_policies.py # Supabase Row-Level Security policies
│   ├── env.py                          # Alembic env wired to config.settings & db.database
│   └── script.py.mako
├── alembic.ini
├── auth/
│   ├── dependencies.py                 # require_active_user, require_admin, get_current_user
│   └── supabase_jwt.py                 # Bearer JWT verification & user auto-provisioning
├── config/
│   ├── prompts.py                      # Domain-agnostic LLM scoring prompts
│   └── settings.py                     # Pydantic v2 BaseSettings
├── db/
│   ├── database.py                     # Lazy/test-safe engine, pooling, :6543 support
│   └── models.py                       # SQLAlchemy 2.0 DeclarativeBase ORM models (16 tables)
├── frontend/
│   ├── src/
│   │   ├── __tests__/                  # Vitest suites: ShellAndAuth, LoginAndOnboarding, MatchesAndTracker, SettingsAndApp
│   │   ├── components/                 # Layout, ProtectedRoute, AdminRoute, NotificationDrawer, MatchDetailDrawer, SkeletonCard
│   │   ├── context/                    # AuthContext & authContextValue
│   │   ├── hooks/                      # useAuth
│   │   ├── lib/                        # supabase.ts, api.ts, schedule.ts
│   │   ├── pages/
│   │   │   ├── onboarding/             # OnboardingWizard + Step1..Step8 + TagInput + wizardConstants
│   │   │   ├── AccountPage.tsx
│   │   │   ├── LoginPage.tsx
│   │   │   ├── MatchesInboxPage.tsx
│   │   │   ├── PlaceholderPage.tsx
│   │   │   ├── PreferencesPage.tsx
│   │   │   ├── PrivacyPage.tsx
│   │   │   ├── ProfilePage.tsx
│   │   │   └── TrackerPage.tsx
│   │   ├── test/setup.ts
│   │   ├── types/api.ts
│   │   ├── App.css
│   │   ├── App.tsx                     # Clean <150-line React Router route table
│   │   ├── index.css
│   │   └── main.tsx
│   ├── .oxlintrc.json
│   ├── package.json
│   ├── tsconfig.app.json
│   └── vite.config.ts                  # Dev proxy (/api -> 127.0.0.1:8000) + Vitest jsdom config
├── pipeline/                           # 5-stage worker pipeline (ingest, enrich, match, review, notify, retention)
├── routers/                            # 8 FastAPI routers (health, auth_invites, profile, preferences, sources_companies, matches, notifications, account)
├── scripts/
│   ├── export_v2_backup.py             # Pre-migration v2 backup export
│   ├── load_test.py                    # 50-user capacity & cost benchmark harness
│   └── migrate_v2_to_v3.py             # Idempotent v2-to-v3 data migration
├── sources/                            # SourceAdapter contract & registry
├── tests/                              # Offline pytest unit, security, isolation & router tests
├── tools/                              # Resume parser, crypto, log filter, matchers, email/scraper helpers
├── .env.example                        # Grouped v3 environment template
├── Multi_User_Upgrade_Plan.md          # Full v3 architecture & roadmap
├── README.md
├── main.py                             # FastAPI entrypoint mounting all 8 routers + SPA
├── render.yaml                         # Render build/start configuration
├── run_pipeline.py                     # Stage-based worker CLI
├── requirements.txt                    # Points to requirements-web.txt
├── requirements-web.txt                # Thin Render web runtime dependencies
├── requirements-worker.txt             # Worker dependencies (-r web + LLM/scraping/ML)
└── requirements-dev.txt                # Full dev & test dependencies (-r worker + pytest)
```

---

## Quick Start Guide

### Prerequisites

- Python 3.11+ (tested on Python 3.13)
- Node.js 18+ with `npm` (for developing and building `frontend/`)

### 1. Clone & Install Backend Dependencies

```bash
git clone https://github.com/Manthanraut13/Autonomous-Internship-Agent.git
cd Autonomous-Internship-Agent

python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\activate
# Linux / macOS:
source venv/bin/activate

# For full local development & running tests:
pip install -r requirements-dev.txt

# (Or for web-only runtime: pip install -r requirements-web.txt)
# (Or for worker-only runtime: pip install -r requirements-worker.txt)
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
```

For local frontend development with Supabase OAuth, set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` in `frontend/.env` (or root `.env` if exported), and keep server-only secrets (`SUPABASE_JWT_SECRET`, `SUPABASE_SERVICE_ROLE_KEY`, `KEY_ENCRYPTION_SECRET`, `GROQ_API_KEY`) strictly on the backend.

### 3. Run Database Migrations & Backend Server

```bash
python -m alembic upgrade head
uvicorn main:app --reload --port 8000
```

### 4. Frontend Setup & Local Dev Server

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite serves the React frontend at `http://localhost:5173` and proxies all `/api/*` requests directly to `http://127.0.0.1:8000` (`frontend/vite.config.ts`).

For a production build served directly by FastAPI on `:8000`:

```bash
cd frontend
npm run build
cd ..
uvicorn main:app --port 8000
```

### 5. Execute Worker Pipeline CLI (Dry Run)

```bash
python run_pipeline.py --stage all --dry-run
```

---

## Offline Verification Commands

All unit, API, security, lint, typecheck, and build checks below run completely offline without external Supabase or Groq credentials.

### Backend (`pytest`)

Includes Phase 3 suites `tests/test_phase3_m1_routers.py`, `tests/test_api_user_flows.py`, and `tests/test_upload_security.py` alongside the Phase 0–2 backend tests:

```powershell
# PowerShell:
$env:DATABASE_URL="sqlite:///:memory:"; $env:TESTING="1"; python -m pytest tests/ -q
```

```bash
# Bash:
DATABASE_URL=sqlite:///:memory: TESTING=1 python -m pytest tests/ -q
```

### Frontend (`oxlint`, TypeScript, Vitest, Vite Build)

`frontend/package.json` defines `dev` (`vite`), `build` (`tsc -b && vite build`), `lint` (`oxlint`), `test` (`vitest run`), and `preview` (`vite preview`), covering `frontend/src/__tests__/` (`ShellAndAuth.test.tsx`, `LoginAndOnboarding.test.tsx`, `MatchesAndTracker.test.tsx`, `SettingsAndApp.test.tsx`). Run inside `frontend/` (after `npm install`):

```bash
npm run lint
npx tsc -b --noEmit
npm test
npm run build
```

On Windows, if Vitest's default parallel `forks` pool hits worker timeouts, pass `--maxWorkers=1`:

```powershell
.\node_modules\.bin\vitest.cmd run --maxWorkers=1
```

> **Note:** Live **Supabase Google OAuth** sign-in flows and full **Playwright** end-to-end browser runs against live services are intentionally left as manual/later checks (see below).

---

## Database Migrations (Alembic)

Alembic manages PostgreSQL schema changes (`0001_baseline_v2` → `0002_multi_user_schema` → `0003_supabase_rls_policies`):

- **Fresh database (local SQLite or brand-new staging Supabase):**
  ```bash
  python -m alembic upgrade head
  ```
- **Existing v2 production Supabase database** (where `jobs` and `pipeline_runs` already exist):
  ```bash
  python -m alembic stamp 0001_baseline_v2
  python -m alembic upgrade head
  ```
- **Verify no schema drift against `db.models.Base.metadata`:**
  ```bash
  python -m alembic check
  ```

---

## Capacity & Cost Benchmark (`scripts/load_test.py`)

Run the deterministic 50-user capacity simulation (no database writes in `--dry-run`):

```bash
python scripts/load_test.py --users 50 --dry-run
python scripts/load_test.py --users 50 --dry-run --json
```

---

## Environment Configuration

See `.env.example` for the complete, grouped variable template:

| Group | Key Variables | Notes |
|---|---|---|
| **Web & Auth** | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_SERVICE_ROLE_KEY`, `KEY_ENCRYPTION_SECRET`, `GITHUB_DISPATCH_TOKEN`, `GITHUB_REPO`, `ADMIN_EMAILS`, `APP_BASE_URL`, `CORS_ALLOWED_ORIGINS` | Server-only secrets stay on Render; never put service role or encryption keys in `VITE_*` |
| **Database** | `DATABASE_URL`, `DB_USE_NULLPOOL`, `USE_PGVECTOR` | `DATABASE_URL` defaults to `sqlite:///data/agent.db`; set `DB_USE_NULLPOOL=true` for short-lived workers |
| **Worker & LLM** | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_DAILY_TOKEN_LIMIT`, `TOKENS_PER_REVIEW_EST`, `MAX_DAILY_AI_REVIEWS_PER_USER`, `SHIFT_UNUSED_QUOTA_TO_EVENING` | `GROQ_API_KEY` is optional at import time; defaults: `200000` TPD, `900` tok/review, `20` max BYO/user quota |
| **Email** | `EMAIL_API_KEY`, `EMAIL_FROM_ADDRESS` | Transactional digest & admin alert settings (Phase 5) |
| **Sources** | `ADZUNA_APP_ID`, `ADZUNA_API_KEY`, `USER_AGENT_CONTACT` | Official aggregator keys & polite `User-Agent` contact (Phase 4) |
| **Backups** | `BACKUP_REPO`, `BACKUP_REPO_TOKEN` | Nightly private backup target (Phase 6) |
| **Testing & Frontend** | `TESTING`, `DEBUG`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Set `TESTING=1` in offline tests to skip import/startup network probes |

---

## Manual External Verification Checklist

Because external vendor dashboards and live browser OAuth sessions require live credentials, verify these manually in staging/production:

1. **Live Supabase Google OAuth & Invite Flow**:
   - Sign in with Google via Supabase on `/login`, confirm `pending` status redirects to invite code redemption, redeem a valid invite code (`POST /api/invites/redeem`), and complete the 8-step onboarding wizard through `/matches`.
2. **Playwright End-to-End Browser Run (Optional / Later Check)**:
   - Run browser verification (`npx playwright test`) against a running `:8000` backend + `:5173` Vite server once staging env vars are configured.
3. **Groq Quotas & Supabase Storage**:
   - Monitor [console.groq.com/settings/limits](https://console.groq.com/settings/limits) and Supabase DB size / `pgvector` extension health (`USE_PGVECTOR=true`).

---

## Production Deployment

- **Web Service (Render)**: Uses `render.yaml` (`buildCommand: "cd frontend && npm ci && npm run build && cd .. && pip install -r requirements-web.txt"`, `startCommand: "uvicorn main:app --host 0.0.0.0 --port $PORT"`, `healthCheckPath: /health`).
- **Scheduled Worker (GitHub Actions)**: `.github/workflows/cron_pipeline.yml` installs `requirements-worker.txt` and runs at `30 3 * * *` and `30 15 * * *` UTC.
- **CI Tests (GitHub Actions)**: `.github/workflows/tests.yml` installs `requirements-dev.txt` and runs `pytest` with `TESTING=1`.

---

## Phase 3 Backend API Reference

All 8 routers are mounted in `main.py` before the `/api/{full_path:path}` JSON 404 handler and SPA fallback. Every user endpoint requires a valid Supabase Bearer JWT (`Authorization: Bearer <jwt>`), active/paused status (`require_active_user`), and isolates data by `current_user.id`.

| Router | Method & Endpoint | Purpose |
|---|---|---|
| `routers/health.py` | `GET /api/health`, `GET /health` | Public liveness & DB connectivity check |
| `routers/auth_invites.py` | `GET /api/me` | Return current user's profile/onboarding/role status |
| `routers/auth_invites.py` | `POST /api/invites/redeem` | Rate-limited, atomic invite code redemption (`pending` → `active`) |
| `routers/profile.py` | `PATCH /api/me/onboarding-step` | Persist onboarding wizard progress (`0..8`) |
| `routers/profile.py` | `GET /api/profile` | Fetch user's structured profile (safe defaults if absent) |
| `routers/profile.py` | `PUT /api/profile` | Update headline, skills, education, experience, and level; rebuild PII-free digest |
| `routers/profile.py` | `POST /api/profile/resume` | Upload PDF (`<=5 MB`, `<=10 pages`), delete temp PDF immediately, strip PII, parse + optional 20%-reserve Groq structuring |
| `routers/profile.py` | `POST /api/onboarding/complete` | Record privacy acceptance, ensure profile & preferences exist, set `onboarding_step=8` |
| `routers/preferences.py` | `GET /api/preferences` | Fetch user's search, filter, source, watchlist, and digest preferences |
| `routers/preferences.py` | `PUT /api/preferences` | Partially update user preferences (`model_fields_set`) with enum/range/source validation |
| `routers/sources_companies.py` | `GET /api/sources` | List non-legacy job sources with health/yield stats and user enabled flags |
| `routers/sources_companies.py` | `PUT /api/preferences/sources` | Update user's `enabled_sources` validated against active non-legacy sources |
| `routers/sources_companies.py` | `GET /api/companies` | Search/filter tracked companies with user watchlist & muted flags |
| `routers/sources_companies.py` | `PUT /api/watchlist` | Update `watchlist_company_ids` and `muted_company_ids` |
| `routers/matches.py` | `GET /api/matches` | Paginated, filtered, score/date-sorted job matches + `unread_count` + `next_run_eta` |
| `routers/matches.py` | `GET /api/matches/{id}` | Match detail + `job` + `job_facts`; marks `seen_at` and tracks `?ref=digest&nid=<id>` clicks |
| `routers/matches.py` | `PATCH /api/matches/{id}/status` | Update match status (`new\|saved\|applied\|interviewing\|offer\|rejected\|archived`) |
| `routers/notifications.py` | `GET /api/notifications` | List user's notifications newest-first with `unread_count` |
| `routers/notifications.py` | `PATCH /api/notifications/{id}/read` | Mark a single notification as read |
| `routers/notifications.py` | `POST /api/notifications/read-all` | Mark all unread notifications for the current user as read |
| `routers/account.py` | `POST /api/account/pause` | Pause or resume automated scans (`paused` ↔ `active`) |
| `routers/account.py` | `GET /api/account/export` | Downloadable JSON export (`internship-agent-export.json`, never exposing `encrypted_key`) |
| `routers/account.py` | `DELETE /api/account` | Anonymize `LlmUsage`, cascade-delete user data, and delete Supabase Auth user |

---

## License & Author

Distributed under the **MIT License**. See `LICENSE` for details.

### Author
**Manthan Raut**  
- GitHub: [@Manthanraut13](https://github.com/Manthanraut13)  
- LinkedIn: [linkedin.com/in/manthan-raut](https://linkedin.com/in/manthan-raut)
