# Manual Setup Checklist (Before Starting Phase 2)

Complete the **Required Now** tasks below before we start **Phase 2** (the decoupled 5-stage pipeline). Tasks in the **Later Phases** section are listed for reference and do not block Phase 2.

---

## Required Before Phase 2

### 1. Check Live Groq Quotas (`T0.1`)
1. Log in to the [Groq Console](https://console.groq.com/) and open **Settings → Limits** (or **Rate Limits**).
2. Note your free-tier **RPM, RPD, TPM, and TPD** (tokens per day) for:
   - `openai/gpt-oss-120b` (primary)
   - `openai/gpt-oss-20b` / `qwen/qwen3.6-27b` (fallbacks)
3. Keep `GROQ_DAILY_TOKEN_LIMIT` (default `200000`) and `TOKENS_PER_REVIEW_EST` (default `900`) in `.env` aligned with what you see in Groq Console.

---

### 2. Audit Production Supabase & Provision Staging Project (`T0.2`)

#### A. Production Supabase Audit
1. Open your existing **Production** Supabase project → **Project Settings → Usage / Database**.
2. Confirm current DB size is well under **500 MB**.
3. Open **Connect → Connection String → Transaction Pooler (`:6543`)** (IPv4) and note the URI.
4. Open **SQL Editor** and run:
   ```sql
   SELECT name, default_version, installed_version
   FROM pg_available_extensions
   WHERE name = 'vector';
   ```
   - If `vector` is listed, you can set `USE_PGVECTOR=true` (recommended). Otherwise keep `USE_PGVECTOR=false`.
5. Back up your current v2 production data before any future migration:
   ```powershell
   # With production DATABASE_URL set in .env:
   python scripts/export_v2_backup.py
   ```

#### B. Create Staging Supabase Project
1. Create a second free-tier Supabase project for **Staging** (e.g., `internship-agent-staging`).
2. From **Project Settings → API**, copy:
   - `SUPABASE_URL` (Project URL)
   - `SUPABASE_ANON_KEY` (`anon` public key)
   - `SUPABASE_SERVICE_ROLE_KEY` (`service_role` secret — **server-only, never put in `VITE_*`**)
3. From **Project Settings → API → JWT Settings** (or **JWT Keys**), copy:
   - `SUPABASE_JWT_SECRET`
4. From **Connect → Transaction Pooler (`:6543`)**, copy the Postgres URI as your staging `DATABASE_URL` (replace `[YOUR-PASSWORD]`).

---

### 3. Configure Google OAuth (Google Cloud + Supabase Auth)
1. Go to [Google Cloud Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials).
2. Create an **OAuth 2.0 Client ID** (Application type: **Web application**).
3. Under **Authorized redirect URIs**, add your staging (and later prod) Supabase callback URL:
   ```text
   https://<your-staging-project-ref>.supabase.co/auth/v1/callback
   ```
4. Under **OAuth consent screen**, publish the app out of **Testing Mode** (or add your test Google accounts) so invited beta users can sign in without manual allowlisting.
5. In **Supabase Dashboard → Authentication → Providers → Google**:
   - Toggle **Enable Sign in with Google** ON.
   - Paste the Google **Client ID** and **Client Secret**.
6. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Set **Site URL** to `http://localhost:8000` (for local dev; update to your Render URL in prod).
   - Add `http://localhost:8000/**` and `http://localhost:5173/**` to **Redirect URLs**.

---

### 4. Generate Encryption Key & Update `.env`
1. Generate a Fernet master key for **Staging** (generate a separate one later for Production):
   ```powershell
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. Update your local `.env` (refer to `.env.example`) with:
   ```env
   # Web & Auth
   SUPABASE_URL=https://<staging-ref>.supabase.co
   SUPABASE_ANON_KEY=<staging-anon-key>
   SUPABASE_JWT_SECRET=<staging-jwt-secret>
   SUPABASE_SERVICE_ROLE_KEY=<staging-service-role-key>
   KEY_ENCRYPTION_SECRET=<generated-fernet-key>
   ADMIN_EMAILS=<your-google-email@gmail.com>
   APP_BASE_URL=http://localhost:8000
   CORS_ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8000

   # Database (Staging Supabase Pooler)
   DATABASE_URL=postgresql://postgres.<staging-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   USE_PGVECTOR=false   # Set true if pgvector check in Step 2A succeeded

   # Worker & LLM
   GROQ_API_KEY=<your-groq-api-key>
   GROQ_DAILY_TOKEN_LIMIT=200000
   TOKENS_PER_REVIEW_EST=900

   # Frontend Vite (public only)
   VITE_SUPABASE_URL=https://<staging-ref>.supabase.co
   VITE_SUPABASE_ANON_KEY=<staging-anon-key>
   ```

---

### 5. Run Phase 1 Migrations on Staging Supabase & Verify RLS
1. Run Alembic migrations against your **Staging** `DATABASE_URL`:
   ```powershell
   alembic upgrade head
   ```
   *(If `alembic` is not in your venv, install dev dependencies with `pip install -r requirements-dev.txt` or run with your system Python that has `alembic` installed.)*
2. Verify in **Staging Supabase Dashboard**:
   - **Table Editor**: All 16 tables exist (`users`, `invite_codes`, `user_profiles`, `user_preferences`, `sources`, `companies`, `jobs`, `job_facts`, `user_job_matches`, `llm_usage`, `user_api_keys`, `pipeline_runs`, `pipeline_events`, `notifications`, `audit_log`, `company_suggestions`).
   - **Database → Tables / Policies**: Every table shows **RLS Enabled**, and `sources` contains the 11 seeded rows (`ats_greenhouse` .. `curated_feeds` + `legacy_v2`).
3. Verify the local API boots against Staging:
   ```powershell
   uvicorn main:app --reload --port 8000
   ```
   Open `http://localhost:8000/api/health` and confirm `{"status": "healthy", "database": "connected", "version": "3.0.0"}`.

---

## Before Starting Phase 3 (Post-Phase 2 Checklist)

Complete these quick checks before we start **Phase 3** (Onboarding Wizard & User Dashboard):

### 1. Update GitHub Actions Secrets & Variables (for `cron_pipeline.yml`)
1. Go to your GitHub Repository → **Settings → Secrets and variables → Actions**.
2. Under **Repository secrets**, ensure these are set (using your Staging values for now):
   - `DATABASE_URL` (Staging `:6543` transaction pooler URI)
   - `GROQ_API_KEY`
   - `KEY_ENCRYPTION_SECRET` (your valid 44-char Fernet key)
3. Under **Repository variables**, set:
   - `USE_PGVECTOR` = `true` (since you enabled `pgvector`)
   - `APP_BASE_URL` = `http://localhost:8000` (update to your Render URL at launch)
4. *(Optional cleanup)* Remove legacy v2 secrets (`GMAIL_*`, `TWILIO_*`, `RECIPIENT_EMAIL`) once you no longer run v2.

### 2. Smoke-Test the Phase 2 Pipeline
1. Run a dry-run locally against your staging DB:
   ```powershell
   python run_pipeline.py --stage all --sources remotive --dry-run
   ```
2. *(Optional)* In GitHub **Actions → Scheduled Multi-User Internship Pipeline → Run workflow**, trigger a manual run with `sources = remotive` to confirm `prepare-run` → `ingest` → `match-and-notify` (including `fastembed` cache) completes cleanly.

### 3. Verify Frontend `.env` & Node.js Tooling for Phase 3
1. In `.env`, confirm:
   - `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` contain your real Staging Supabase URL and `anon` key (no `<staging-anon-key>` placeholder).
   - `CORS_ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8000` is **not** overwritten by an empty `CORS_ALLOWED_ORIGINS=` line.
2. Confirm Node.js & npm are ready in `frontend/`:
   ```powershell
   node -v
   npm -v
   ```

---

## Can Wait Until Later Phases (Reference Only)
You do **not** need these before Phase 2, but you will need them as we reach Phases 4–7:
- **Phase 4 (Job Sources):** Register `ADZUNA_APP_ID` and `ADZUNA_API_KEY` on the Adzuna Developer Portal, and set `USER_AGENT_CONTACT` in `.env`.
- **Phase 5 (Email Digests):** Set up a transactional email provider (Resend / Brevo / SendGrid), verify domain **SPF, DKIM, and DMARC** DNS records, and set `EMAIL_API_KEY` and `EMAIL_FROM_ADDRESS`.
- **Phase 6 (Admin Trigger & Backups):** Create a fine-grained `GITHUB_DISPATCH_TOKEN` (Actions read/write), `GITHUB_REPO`, and a private `BACKUP_REPO` + `BACKUP_REPO_TOKEN`.
- **Phase 3 / Phase 7 (Render Production Cutover):** Update Render Dashboard environment variables per `render.yaml`, confirm only 1 free web service exists, and check Render Billing build-minute/bandwidth limits.
