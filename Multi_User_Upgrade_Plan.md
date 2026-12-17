# Autonomous Internship Agent v3: Multi-User Upgrade Plan

**Goal:** turn the personal agent into a product that friends and batch-mates (any background, any field) can use with zero technical setup. Everything is controlled from each user's own dashboard.

**Status:** planning document, produced after a requirements interview. Capacity figures were checked against vendor docs on 2026-12-05 and 2026-12-06 (sources at the end). Vendor limits change, so each figure carries a "re-verify" note where it drives a decision.

**Revision 2 (2026-12-06):** (1) the database is **already on Supabase**, so every Neon and Render-Postgres assumption is replaced and Supabase Auth is used for sign-in; (2) job sourcing is now **company-first** (ATS APIs, career-page JSON-LD, aggregator APIs, curated feeds) and **LinkedIn, Indeed and Wellfound are removed**. Sections 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16 and 18 changed.

---

## 1. Decisions locked in the interview

| Topic | Decision |
|---|---|
| Audience and scale | Invite-only beta, **under 50 users**. Paid plan comes after the beta succeeds. |
| Access | **Invite code + Google sign-in through Supabase Auth.** |
| Job scope | **Any field, any role.** The scoring rubric must adapt to each user's profile, not just AI roles. |
| Apply mode | **Find and score only.** The user clicks through and applies themselves. No auto-apply. |
| Notifications | **Email digest + in-app inbox.** WhatsApp/Twilio is dropped from the user path. |
| Scoring cost | Free daily AI-review quota per user (**at most 20/day, tunable after load testing**). After the quota the user can add their own API key, or wait for the daily reset. Paid plan later. |
| Schedule | **Same schedule for everyone** (existing 9 AM and 9 PM IST runs). Users control on/off and which digests they get, not the clock. |
| Scraping model | **Shared scrape once per run, then per-user matching.** |
| Sources | **Company-first.** Backbone is public company ATS APIs (Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee), generic career pages read through JSON-LD, official aggregator APIs (Adzuna and similar, plus Remotive and Himalayas) and curated feeds. **LinkedIn, Indeed and Wellfound are removed.** Users pick sources and can follow specific companies. |
| Company list | **Admin seed list plus user suggestions.** Admin approves suggestions, and the system auto-detects each company's ATS. |
| Database | **Supabase (already connected, free plan).** Replaces the earlier Render or Neon Postgres idea. |
| Onboarding | **Guided wizard.** |
| Resume data | **Store resume text and parsed profile only. Delete the PDF** after parsing. |
| Hosting budget | **Free tiers only** (Render, Supabase, GitHub Actions). |
| Admin | **Full admin panel with analytics.** |
| Frontend | **New design pass around the multi-user flow**, reusing the cold-light palette and Google Sans from the earlier Stitch prompt. |

---

## 2. Capacity audit (the findings that shape the design)

### 2.1 Summary: what breaks if we simply "add users" to today's system

| # | Finding | Impact | Fix in this plan |
|---|---|---|---|
| 1 | **Groq free limits are per organization, not per user.** Listed for `openai/gpt-oss-120b` and `-20b`: 30 req/min, 1K req/day, 8K tokens/min, **200K tokens/day**. | One shared key cannot give 50 users 20 AI reviews each. See 2.2. | Scoring funnel, token budget governor, BYO key, multi-model rotation (section 6, 10). |
| 2 | **Supabase free plan: 500 MB database, no automatic backups, project pauses after one week of inactivity, two active projects per organization.** The database is already here. | Storage is now the tightest limit, and a paused project takes the whole app down. | Store only relevant jobs, 30-day retention, scheduled export as a backup, twice-daily runs count as activity, plus a watchdog (sections 4 and 9). |
| 3 | **Render free web service spins down after 15 min idle** (about 1 min to wake) and gets 750 instance hours per month per workspace. | Slow first load for users. Heavy work in the web process is risky. | Keep the web service thin. All scraping and scoring runs in GitHub Actions (section 5, 9). |
| 4 | **GitHub scheduled workflows can be delayed or dropped under load**, especially at the top of the hour. Public repos get schedules auto-disabled after 60 days without repo activity. | Missed or late runs, silent stoppage. | Keep `:30` cron minutes, add a missed-run watchdog and a manual admin trigger (section 9). |
| 5 | **Private-repo Actions allowance is a $12/month credit** (about 2,000 Linux 2-core minutes, my calculation). Public repos are free on standard runners. | Multi-platform multi-user runs take longer than today's. | Demand-driven scraping, caching, time budget per run (section 9.3). |
| 6 | Existing DB pool is `pool_size=10, max_overflow=20`. | Can exhaust the shared connection capacity of a free-tier Postgres. | Use Supabase's pooler connection string and a small pool (section 9.2). |
| 7 | Consumer job boards (LinkedIn, Indeed, Wellfound) block scrapers, especially from datacenter IPs like GitHub runners, and scraping them conflicts with their terms. | Empty or failing sources, and legal exposure for a public tool. | **Removed from the product.** Replaced by company ATS public APIs, JSON-LD career pages, aggregator APIs and curated feeds (section 7). |

### 2.2 Groq token budget math (the most important number in this document)

Assumptions to validate in Phase 0: after the redesign, one AI review costs about **900 tokens** (compact profile digest about 350, compact job facts about 300, output about 150, plus rubric overhead).

| Scenario | AI reviews needed per day | Tokens per day | vs. 200K free limit |
|---|---|---|---|
| 10 users x 20 reviews | 200 | 180K | Fits, barely |
| 25 users x 20 reviews | 500 | 450K | 2.3x over |
| 50 users x 20 reviews | 1,000 | 900K | **4.5x over** |
| 50 users x 4 reviews | 200 | 180K | Fits |

**Conclusion:** on one shared free key, the sustainable quota at 50 users is **about 3 to 4 AI reviews per user per day** (3 after keeping a 20% reserve), not 20. The design therefore separates two kinds of scoring:

- **Quick Match score (free, unlimited):** rules + local embeddings + skill overlap. Computed for every candidate job for every user. No LLM tokens.
- **AI Review (quota-limited):** the LLM adds a 0-100 refined score, reasoning and key matches for the user's top-ranked jobs only.

The per-user daily AI quota is **dynamic**: `quota = min(20, floor(0.8 * tokens_left_today / (active_users * tokens_per_review)))`, with the 20% reserve for profile parsing and retries. Users who add their own key bypass the shared budget and get the full 20.

Ways to stretch the budget further (all in scope):
1. Use more than one model. Limits are listed per model, so the existing fallback cascade (`gpt-oss-120b`, `gpt-oss-20b`, others) can roughly multiply the daily budget. Confirm per-model limits in the Groq console.
2. Put the static part of the prompt (rubric and profile digest) first, so cached tokens do not count toward limits per Groq's docs.
3. Cache everything: one extraction per unique job, one profile digest per resume hash.
4. Move AI reviews to the 9 PM run for users who have not used their quota in the morning (optional tuning).

### 2.3 Other capacity estimates (validate in Phase 0 load test)

| Resource | Limit (verified) | Estimated beta usage | Verdict |
|---|---|---|---|
| Supabase database size | 500 MB per project | Jobs about 120 MB (about 500 stored jobs/day x 8 KB x 30 days) + embeddings about 25 MB + matches about 30 MB + events, users, indexes about 70 MB = **roughly 250 MB** | Fits with about 50% headroom **only if** jobs are filtered before storing (section 7.3). A raw dump of every ATS job would not fit |
| Supabase egress | 5 GB per month (plus 5 GB cached) | Dashboard traffic about 0.3 GB + worker reads about 20 MB/day = **about 1 GB** | OK. The worker must read only new rows, not the whole pool |
| Supabase pause | Pauses after 7 days of inactivity | Two runs per day count as activity | OK while runs succeed. The watchdog covers the case where they stop |
| Supabase backups | None on free | n/a | Nightly export to a private storage location (section 9.3) |
| Render hours | 750 hours per month per workspace | One always-on service uses about 744 hours | Fits only if this is the **only** free web service in the workspace |
| GitHub Actions (private repo) | About 2,000 min/month (derived from $12 credit) | 2 runs/day x about 20-26 min x 30 days = **1,200-1,560 min** | Fits, but tight. A public repo avoids the limit |
| GitHub Actions (public repo) | Free on standard runners | Same runs | Free, but source code is public and schedules disable after 60 days without activity |
| GitHub jobs | 6 hours per job, 20 concurrent jobs on Free | Longest job about 25 min | Fine |
| Email | Provider-specific, **re-verify before choosing** | 50 users x 2 digests = up to 100 emails/day | Fine on any free tier checked below |

**Re-verify before launch:** Render bandwidth and build minutes (not stated on the docs page, check the dashboard billing page), Supabase pooler connection limits, Groq limits for your org, and the email provider's current free tier.

---

## 3. Target architecture

```
                 +--------------------------------------------------+
                 |  Browser: React SPA (user dashboard + admin)     |
                 +----------------------+---------------------------+
                                        | HTTPS (cookie session)
                 +----------------------v---------------------------+
                 |  Render free web service: FastAPI (thin)         |
                 |  auth, preferences, matches API, quota API,      |
                 |  admin API, static SPA. No scraping, no models.  |
                 +----------------------+---------------------------+
                                        | pooled connection
                 +----------------------v---------------------------+
                 |  Supabase Postgres + Auth (system of record)     |
                 +----------------------^---------------------------+
                                        | direct writes
 +--------------------------------------+--------------------------------------+
 |  GitHub Actions worker (cron 03:30 and 15:30 UTC + admin dispatch)           |
 |  1 INGEST  : query planner -> source adapters (parallel) -> global job pool|
 |  2 ENRICH  : dedupe, extract facts, embed new jobs (local model, no tokens)  |
 |  3 MATCH   : per user hard filters -> Quick Match score -> top-N shortlist   |
 |  4 REVIEW  : AI Review for top-K within each user's quota and token budget   |
 |  5 NOTIFY  : build digests, send email, write in-app inbox, close run        |
 +------------------------------------------------------------------------------+
```

Principles:
- **The database is the only shared state.** The web app and the worker never call each other directly, except the admin "run now" button which uses GitHub's workflow dispatch.
- **Stages are idempotent and resumable.** Each stage records progress, so a rerun after a failure continues instead of redoing work or double-sending emails.
- **Every query is scoped by user**, and Supabase **row-level security (RLS)** enforces it again inside the database. There is no endpoint that returns another user's data.

---

## 4. Data model (new and changed tables)

Migrate to **Alembic** migrations. Today's `Job`, `PipelineRun` and status data are preserved and mapped into the new schema (see 12.2).

| Table | Key columns | Purpose |
|---|---|---|
| `users` | id (uuid, same as `auth.users.id` from Supabase Auth), email, name, role (`user`/`admin`), status (`active`/`paused`/`banned`), invite_id, onboarding_step, created_at, last_seen_at | App-level profile row linked to the Supabase Auth account |
| `invite_codes` | id, code (random, unique), created_by, max_uses, used_count, expires_at, note, revoked | Beta access control |
| `user_profiles` | user_id, resume_text, resume_hash, headline, skills (JSON), education (JSON), experience (JSON), experience_level, profile_digest (compact text for prompts), profile_embedding, updated_at | Parsed resume or manually built profile |
| `user_preferences` | user_id, job_types (JSON), target_roles (JSON), fields (JSON), include_keywords, exclude_keywords, exclude_companies, locations, remote_mode (`remote`/`hybrid`/`onsite`/`any`), min_stipend (nullable), max_age_days, min_quick_score, enabled_sources (JSON), watchlist_company_ids (JSON), muted_company_ids (JSON), digest_mode (`morning`/`evening`/`both`/`off`), updated_at | Everything the user controls |
| `sources` | key (e.g. `ats_greenhouse`, `jsonld_careers`, `adzuna`), display_name, kind (`ats_api`/`jsonld`/`aggregator_api`/`feed`), globally_enabled, status (`healthy`/`degraded`/`down`), consecutive_failures, last_success_at, avg_yield, notes | Registry that drives the picker and health badges |
| `jobs` | id, dedupe_key (normalized title+company+location), canonical_url, apply_url, title, company, company_id (nullable), location, remote_flag, job_type, description (trimmed), posted_at, first_seen_at, last_seen_at, source_key, sources (JSON) | **Global shared pool** |
| `job_facts` | job_id, required_skills, seniority, domain, summary, embedding, extracted_by | Cached extraction, one per job |
| `user_job_matches` | user_id, job_id, quick_score, ai_score, ai_reasoning, key_matches, status (`new`/`saved`/`applied`/`interviewing`/`offer`/`rejected`/`archived`), seen_at, notified_at, created_at | Per-user results and tracker |
| `llm_usage` | id, user_id (nullable for system), date, model, key_source (`shared`/`user`), calls, tokens_in, tokens_out | Quota and cost tracking |
| `user_api_keys` | user_id, provider, encrypted_key, last4, validated_at | Optional BYO key, encrypted at rest |
| `pipeline_runs` | id, trigger (`cron`/`manual`), started_at, finished_at, status, stage, stats (JSON), gh_run_url | Run history and GH-minute tracking |
| `pipeline_events` | run_id, ts, level, stage, message, platform | Admin live log (replaces in-process SSE) |
| `notifications` | id, user_id, type, channel, payload, sent_at, status, error | Email and in-app delivery log |
| `audit_log` | id, actor_id, action, target, ts, meta | Admin actions and security events |
| `companies` | id, name, domain, careers_url, ats_type (`greenhouse`/`lever`/`ashby`/`smartrecruiters`/`recruitee`/`jsonld`/`none`), ats_slug, status (`pending`/`verified`/`broken`/`unsupported`/`rejected`), added_by (`admin`/`user`/`feed`), tags (JSON: region, industry), last_checked_at, last_job_count, consecutive_failures | Company registry that drives ATS and career-page fetching |
| `company_suggestions` | id, user_id, name_or_url, status (`open`/`approved`/`rejected`/`duplicate`), detected_company_id, reviewed_by, created_at | User requests to add a company, reviewed by admin |

Indexes: `jobs(dedupe_key)`, `jobs(last_seen_at)`, `user_job_matches(user_id, status, created_at)`, `llm_usage(date, user_id)`.

**Retention (keeps Supabase under 500 MB):** nightly job deletes pool jobs older than 30 days unless a user has them as saved, applied, interviewing or offer. Delete `pipeline_events` older than 14 days. Store only jobs that pass the early-career or user-filter check (section 7.3), and keep trimmed descriptions. Monitor database size in admin with a warning at 350 MB.

**Row-level security:** enable RLS on every user-owned table (`user_profiles`, `user_preferences`, `user_job_matches`, `user_api_keys`, `notifications`, `company_suggestions`) with a policy of "row user_id equals the signed-in user". Shared tables (`jobs`, `companies`, `sources`) are readable by signed-in users and writable only by the worker and admin. The worker connects with the database role and bypasses RLS, so its code must set `user_id` explicitly and be covered by tests.

---

## 5. Pipeline redesign (multi-user)

### 5.1 Stages

| Stage | What it does | Tokens used |
|---|---|---|
| 1 INGEST | The **query planner** collects every active user's enabled sources, target roles, locations and watched companies, normalizes them and merges duplicates. Company sources fetch every `verified` company (rotating oldest-checked first if over the per-run cap). Aggregator and feed sources run capped queries built from the merged user needs (fairness: round-robin across users so one user cannot dominate). Sources nobody selected are skipped. Jobs are filtered before they are stored (section 7.3). Adapters run in parallel across hosts with per-host rate limits and jitter. | 0 |
| 2 ENRICH | Dedupe against the pool (normalized URL, apply URL and title+company key, as today). When the same job arrives from several sources, keep the company's own ATS link as the canonical apply URL. Extract skills and seniority with rules first. Use the LLM only when rules are inconclusive, and only once per job. Embed new jobs with a small local sentence-embedding model (cached between runs with `actions/cache`). | Small, shared |
| 3 MATCH | Per user: hard filters (job type, seniority vs. level, location and remote mode, freshness, excluded keywords and companies, stipend if known), then **Quick Match score** = weighted semantic similarity + skill overlap + preference fit. Keep the top N (default 40). | 0 |
| 4 REVIEW | **AI Review** for the top K per user, where K is the user's remaining dynamic quota. Uses the user's own key when present. Shared-key reviews stop when the global token budget governor says so. | Budgeted |
| 5 NOTIFY | Build each user's digest from new matches since their last digest, send email, create in-app inbox entries, mark `notified_at`. Close the run and write stats. | 0 |

### 5.2 Generic scoring rubric (replaces the AI-only rubric)

Domain-agnostic, 100 points, the level dimension is driven by the user's declared experience level:

1. **Skills and requirements match** (0-35)
2. **Role and domain alignment** with the user's target roles and fields (0-25)
3. **Level fit** for intern, entry, mid or senior as chosen (0-20). Hard mismatch caps the total below 45.
4. **Experience and project evidence** (0-10)
5. **Preference fit**: location, work mode, stipend, keywords (0-10)

The rubric text sits at the front of every prompt (cache-friendly). Role-specific hints (for example "design portfolio" or "case competitions") come from the user's field, so non-tech users are scored fairly.

### 5.3 Reliability rules

- `concurrency` group so two runs never overlap, plus `timeout-minutes` on every job.
- Per-platform failures never fail the run. They are recorded and shown in admin.
- Each notification has a unique key (`user_id + run_id + type`) so retries do not double-send.
- Hard wall-clock budget for the whole run (target 20 min, limit 35) with graceful stop and "partial" status.

---

## 6. Quota and cost governor

- **Per-user daily AI quota:** dynamic formula from section 2.2, shown in the dashboard as "AI reviews today: 3 of 4, resets at 12:00 AM IST".
- **Global token budget:** worker tracks tokens per model in `llm_usage`. At 80% of the daily limit it stops shared-key reviews and the remaining jobs keep their Quick Match score.
- **Model rotation:** try the primary model, then the others in the cascade, each with its own tracked budget.
- **BYO key flow:** user pastes a Groq key in Settings. Backend validates it with a tiny test call, encrypts it (Fernet with a master key from an environment variable), stores only the encrypted value and last 4 characters, never logs it, never shows it again. When the user's key hits a limit, the UI says so and falls back to Quick Match.
- **Profile parsing budget:** resume parsing uses rules first, with an optional single LLM structuring call per resume hash. Invites are released in waves so onboarding does not burn the daily budget.
- **Privacy in prompts:** contact details (email, phone, address, links) are stripped from resume text before any LLM call.

---

## 7. Job sources and health (company-first)

The backbone moves from consumer job boards to **company career data**, which is public and meant to be read. This removes the blocked-IP and terms-of-service problems of LinkedIn, Indeed and Wellfound.

### 7.1 Source kinds

| Kind | Examples | How it works | Risk |
|---|---|---|---|
| **ATS public APIs** | Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee | Each company hosts its jobs on an applicant-tracking system that exposes a public JSON endpoint with no login. One request per company returns its openings. | Low |
| **Career pages with JSON-LD** | Any company site that marks jobs up for Google | Fetch the careers page or its sitemap and read `<script type="application/ld+json">` blocks of type `JobPosting` (the markup Google Job Search uses). Honor `robots.txt`. | Low to medium. Pages that render jobs only in the browser may have none |
| **Aggregator APIs** | Adzuna and similar (free API key), Remotive, Himalayas | Official or public APIs that cover many employers at once. This is the broad-coverage layer for fields and employers outside the tech ATS world. | Low. Check each quota |
| **Curated feeds** | Community internship lists, RSS or Atom feeds, college and startup job boards | Treated as **lead sources**: each lead yields a company and a link, which goes through ATS detection (7.2). Check each list's license and terms first. | Low |

Public endpoint patterns (from a third-party 2026 comparison article, not vendor docs, so **confirm each against the vendor's official docs in Phase 4**):

```
Greenhouse      https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true
Lever           https://api.lever.co/v0/postings/{company}?mode=json
Ashby           https://api.ashbyhq.com/posting-api/job-board/{board}
SmartRecruiters https://api.smartrecruiters.com/v1/companies/{company}/postings   (detail call per posting for the description)
Recruitee       https://{company}.recruitee.com/api/offers/
```

Known quirks to code for: Greenhouse descriptions are HTML-escaped; Lever timestamps are epoch milliseconds; SmartRecruiters returns 200 with `totalFound: 0` for unknown companies; Recruitee unknown names fail at DNS rather than returning an error; Recruitee dates and employment types use their own formats. Rate limits are not documented in the source, so be conservative.

### 7.2 Company registry and auto-detection

1. **Seed list:** the admin imports a CSV (name, careers URL, optional region and industry tags). Target about **300-500 companies** for launch, mixing startups, mid-size firms and large employers, weighted to the regions and fields of your batch-mates.
2. **ATS detector:** fetch the careers URL, look for known ATS signatures (links or embeds pointing at Greenhouse, Lever, Ashby, SmartRecruiters or Recruitee hosts), derive the slug, then **probe the endpoint** using the quirks above to reject false positives. Verified companies get `status=verified` and an `ats_type`.
3. **Fallback:** no ATS found, try JSON-LD on the careers page and sitemap. If neither works the company is `unsupported` (kept in the registry, and the card can still show a plain "Visit careers page" link if the user follows it).
4. **User suggestions:** in Settings a user submits a company name or careers URL (limit 5 per day). The detector runs immediately. A verified result on a non-blocklisted domain is auto-approved, anything else goes to the admin review queue.
5. **Feeds feed the registry:** every lead from a curated feed is a candidate company and follows the same path.
6. **Maintenance:** companies change ATS vendors, so slugs rot. Three consecutive failures marks a company `broken`, drops it from runs and puts it in the admin queue with a "re-detect" button.

### 7.3 Filter before you store (protects the 500 MB limit)

ATS endpoints return **every** opening at a company, not just internships. Before inserting anything into `jobs`, keep a job only if it passes one of:

- **Early-career rule:** title or description contains terms such as intern, internship, trainee, graduate, apprentice, co-op, student, fresher, junior or entry-level.
- **User-need rule:** it matches the role or field keywords of at least one active user's preferences.

Everything else is dropped in memory. Log counts (fetched, kept, dropped) per source so admin can tune the rules.

### 7.4 Adapter contract

```
class SourceAdapter:
    key: str                       # "ats_greenhouse"
    kind: "ats_api" | "jsonld" | "aggregator_api" | "feed"
    def fetch(self, target) -> list[RawJob]   # target = a company row or a search query
    def health_probe(self) -> bool
```

All adapters return one normalized `RawJob` shape. Adding a source later means one file and one `sources` row. Adding a company means one `companies` row and no code.

### 7.5 Polite fetching rules

- Descriptive `User-Agent` with a contact email, no logins, no CAPTCHA or bot-protection bypass, no proxy rotation.
- Honor `robots.txt` for HTML and JSON-LD fetches. ATS JSON endpoints are public by design, but still stay under about 1 request per second per host.
- Use conditional requests (ETag or If-Modified-Since) where the server supports them, retry only on 429 and 5xx with exponential backoff.
- Show the source and link to the original posting on every card. Users apply on the company's own page (no auto-apply).

### 7.6 Run-time math

500 verified companies x 2 runs per day = about 1,000 requests per day. With a few concurrent requests spread over different hosts, a full company sweep should take **a few minutes**, small next to scoring. SmartRecruiters adds one detail request only for postings that pass the filter. Set a per-run cap (default 600 companies) and rotate by `last_checked_at` if the registry grows past it. Validate real timings in the Phase 0 load test.

### 7.7 Health system

- **Per company:** `last_checked_at`, `last_job_count`, `consecutive_failures` (see 7.2 item 6).
- **Per source:** after each run update `status`, `consecutive_failures` and `avg_yield`. A **circuit breaker** sets a source to `down` after 3 consecutive failures and skips it until a daily probe succeeds.
- The dashboard source picker shows a badge (Healthy, Degraded, Temporarily unavailable) and a count such as "412 companies tracked".
- Admin gets an email when a source goes down, plus a weekly report of broken companies and source yield.

### 7.8 Coverage honesty

ATS-hosted boards skew toward tech companies and startups. Large employers in banking, consulting, manufacturing or retail often use systems with no public API (for example Workday, SuccessFactors, iCIMS or Taleo), which this plan does **not** cover. Mitigations: JSON-LD career pages, aggregator APIs for broad coverage, and user company suggestions. Say this plainly in the onboarding copy ("we search company career pages and job APIs, not every site") and track coverage by field in admin so gaps show up early. If non-tech users report thin results during the beta, the next step is adding more aggregator APIs or a Workday adapter after checking its terms.

### 7.9 Internshala and other India-specific boards

Not part of the removal decision, so left **open**: include only if its `robots.txt` and terms permit automated reading, otherwise skip. Decide in Phase 4.

---

## 8. Dashboard and UX (redesigned for multi-user)

Visual language: the cold-light palette and Google Sans from the earlier Stitch prompt (ice backgrounds, steel-blue / seafoam / terracotta accents, no dark navy or violet). Extend those tokens, do not restart them.

### 8.1 User screens

| Screen | Contents |
|---|---|
| Sign-in | Google button, invite code field (first time), clear error states for invalid, expired or used-up codes |
| **Onboarding wizard** (8 steps, resumable) | 1 Welcome and invite check. 2 Resume upload (PDF, size and type validated) or "build my profile manually" for people without a resume. 3 Review parsed profile (editable skill chips, level, headline). 4 What I want: job types, roles, fields. 5 Where: locations, remote mode. 6 Sources picker (job APIs and company career pages) with health badges, plus an optional company watchlist. 7 Filters: keywords to include and avoid, companies to exclude, minimum stipend, job age. 8 Notifications and review summary, then Activate. A progress bar shows steps left, and every step can be skipped with sensible defaults. |
| **Matches inbox** | Cards sorted by score, with badges "Quick Match" or "AI-reviewed". Filters: platform, score, status, date. Unread count. Detail drawer with reasoning, matching skills and a clear "Apply on [platform]" link. |
| Tracker | Saved, Applied, Interviewing, Offer, Rejected, Archived. Drag between columns or use a status menu. |
| Preferences | Every wizard field editable later, with plain-language labels and a "what does this do" tooltip. |
| Sources and companies | Enable or disable each source, see health, follow or mute companies, suggest a company (admin approves). |
| Profile | Edit parsed skills, level and headline. Replace resume (old text overwritten, PDF never kept). |
| Usage and quota | AI reviews used today, reset time, "Add my own key" with an inline step-by-step guide, key status. |
| Account | Pause or resume the agent, digest settings, **export my data**, **delete my account and data**. |

UX rules for non-technical users: no jargon (say "AI Review", not "LLM scoring"), plain-language errors with a next step, empty states that explain what happens at the next run ("Next matches arrive at 9:00 PM IST"), and skeleton loaders to hide the cold-start wait.

### 8.2 Admin screens (role-gated)

| Screen | Contents |
|---|---|
| Overview analytics | Signups, active users (DAU/WAU), onboarding funnel completion, matches viewed, saved and applied, digest open proxy (click-throughs), error rate |
| Users | List, status, last seen, quota use. Pause, ban, restore, resend invite, view (not edit) a user's preferences summary |
| Invites | Create codes with max uses and expiry, revoke, see who used which |
| Sources and companies | Source health and yield, company registry (import CSV, verify, re-detect, approve suggestions), broken-company queue, coverage by field |
| Pipeline | Run history, per-stage timings, live log (served from `pipeline_events`), "Run now" button (workflow dispatch), GH minutes used this month |
| LLM usage | Tokens per day, per model, per user, shared versus user key, budget remaining, forecast of days until limit |
| Infra health | DB size versus 500 MB (alert at 350 MB), days since last database activity (Supabase pause risk), Render hours, email sends, missed-run alert state, last backup export |
| Audit log | Admin actions and security events |

Charts follow the same palette and use accessible color pairs (score green, amber and rose).

---

## 9. Deployment and scheduling plan

### 9.1 Hosting layout

| Component | Where | Notes |
|---|---|---|
| Web API and SPA | **Render free web service** | Only free web service in the workspace so hours fit under 750. Optional uptime pinger every 10 minutes during the beta to avoid cold starts (about 744 hours/month, just under the cap). Re-check Render's rules before relying on this. |
| Database and Auth | **Supabase free (already connected)** | Use Supabase's **pooler** connection string for both the web app and the worker (GitHub runners are IPv4, and the direct connection may be IPv6 only on the free plan, so re-check the current Connect page). Require SSL. Use a second free project as staging, which uses both free slots. |
| Worker | **GitHub Actions** | Private repo if code must stay private (watch minutes), otherwise public repo (free minutes but 60-day inactivity rule). |
| Email | One transactional email provider with a verified sender domain | Choose after checking current free tiers. Unverified senders land in spam. |
| Optional later | Static SPA on a free static host | Removes the cold-start feel for page loads. Skip for the beta because it adds cookie and CORS complexity. |

### 9.2 Database connection settings

```
pool_size=3, max_overflow=2, pool_pre_ping=True, pool_recycle=300,
connect_args={"connect_timeout": 15}
```

If you use the transaction-mode pooler (port 6543), disable prepared statements in the driver. Retry the first connection once or twice. A **paused** Supabase project needs a manual unpause in the dashboard, so the watchdog alert below matters.

### 9.3 GitHub Actions scheduling

- Keep crons at `30 3 * * *` and `30 15 * * *` UTC (9:00 AM and 9:00 PM IST). The :30 minute avoids the busy top of the hour.
- Workflow must live on the **default branch**.
- Structure: job 1 `ingest` as a matrix over only the platforms at least one active user selected, job 2 `match-and-notify` that depends on it. Matrix keeps wall time short but each job pays setup minutes, so use `actions/cache` for pip and the embedding model.
- Add `concurrency: { group: pipeline, cancel-in-progress: false }` and `timeout-minutes: 35`.
- **Watchdog:** a small scheduled workflow (or the web app on any admin request) checks the last successful `pipeline_runs` row. If more than 26 hours old, email the admin. This also protects against the Supabase one-week inactivity pause.
- **Backups:** the free plan has none, so add a nightly job that exports the user tables (`user_profiles`, `user_preferences`, `user_job_matches`, `companies`) to a private store. Test a restore once before launch.
- **Public repo only:** the 60-day inactivity rule disables schedules. The watchdog catches it, and a tiny periodic commit to a status file (or re-enabling the workflow) prevents it.
- Admin "Run now" uses a fine-grained token with Actions write permission, stored only in Render environment variables.
- Track our own minutes: sum `pipeline_runs` durations per month and show it in admin (GitHub's token cannot read billing).

### 9.4 Environment variables and secrets

Render (web): `DATABASE_URL` (pooler), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_SERVICE_ROLE_KEY` (server only), `KEY_ENCRYPTION_SECRET`, `GITHUB_DISPATCH_TOKEN`, `GITHUB_REPO`, email provider key, `ADMIN_EMAILS`, `APP_BASE_URL`.

GitHub secrets (worker): `DATABASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `KEY_ENCRYPTION_SECRET`, email provider key, optional Adzuna app id and key, `APP_BASE_URL`.

Never commit `.env`. The Google client ID and secret live in the Supabase dashboard, not in code. Never ship the service-role key to the browser. Rotate the master encryption key only with a documented re-encryption step.

---

## 10. Security and privacy

- **Auth:** **Supabase Auth with the Google provider.** The browser signs in through Supabase, and the FastAPI backend verifies the Supabase JWT on every request (signature, expiry, audience). Role comes from the `users` table, never from anything the client sends. Replaces the single shared admin password. Keep tokens out of logs.
- **Authorization:** every query filters by the signed-in user, and **RLS policies** enforce the same rule in the database. Admin routes require `role=admin`. Add tests that try to read another user's data through the API and directly with a user token. Both must fail.
- **Invite codes:** random, single or limited use, expiry, rate-limited attempts. Enforced **server side right after the first Google sign-in**: an account with no redeemed invite stays in `status=pending` and gets no data access, and is cleaned up after a few days. Google sign-in alone must never grant access.
- **Uploads:** accept PDF only, check magic bytes, 5 MB limit, page cap, parse time limit, process from a temp file and **delete it immediately**. Only text and parsed fields are stored.
- **Secrets:** BYO keys encrypted at rest, redacted from logs, never returned by any API.
- **Rate limiting** on login, invite check, upload and any LLM-triggering endpoint.
- **Data rights:** self-service export and permanent delete (user, profile, matches, keys, usage rows anonymized).
- **Privacy notice:** short plain-language page in onboarding explaining what is stored, that resume text is sent to an AI provider with contact details removed, and how to delete everything.
- **Logging:** structured logs with no resume text, tokens or keys.

---

## 11. API changes (summary)

| Group | Endpoints |
|---|---|
| Auth | Sign-in and sessions come from Supabase Auth in the browser. API: `POST /api/invites/redeem`, `GET /api/me`. Every call carries the Supabase JWT |
| Onboarding and profile | `POST /api/profile/resume`, `GET/PUT /api/profile`, `GET/PUT /api/preferences`, `POST /api/onboarding/complete` |
| Sources and companies | `GET /api/sources` (with health), `PUT /api/preferences/sources`, `GET /api/companies`, `PUT /api/watchlist`, `POST /api/companies/suggest` |
| Matches and tracker | `GET /api/matches` (filters, paging), `GET /api/matches/{id}`, `PATCH /api/matches/{id}/status` |
| Quota and keys | `GET /api/usage`, `PUT /api/keys/groq`, `DELETE /api/keys/groq` |
| Account | `POST /api/account/pause`, `GET /api/account/export`, `DELETE /api/account` |
| Admin | `/api/admin/overview`, `/users`, `/invites`, `/sources`, `/companies` (import, verify, review queue), `/runs`, `/runs/{id}/events` (SSE), `POST /runs/trigger`, `/llm-usage`, `/infra`, `/audit` |
| Health | `GET /api/health` (kept) |

Removed: the single-admin login and the in-process `POST /api/run-pipeline` as a user feature.

---

## 12. Roadmap

Estimated about 9-10 weeks at the earlier pace. Each phase ends with the existing AGENT.md routine: simple-language build explanation, README update and commented code.

### Phase 0: Foundations and measurement (3-4 days)
- Confirm Groq limits in the console, measure real tokens per review and per resume parse.
- Create a second free Supabase project as staging (the free plan allows two active projects, so production plus staging uses both), set up Alembic against the existing database, and take a full manual export of the current data first.
- Build a **load-test harness**: 50 synthetic users with varied preferences against a saved job pool.
- **Done when:** measured numbers replace the assumptions in section 2 and the quota formula is calibrated.

### Phase 1: Multi-user core (1 week)
- New schema and migrations, Supabase Auth with Google, invite redemption, RLS policies, role checks.
- Migrate existing data (12.2).
- **Done when:** two test users cannot see each other's data through the API or directly in the database (automated tests) and an invite works end to end.

### Phase 2: Pipeline refactor (1.5 weeks)
- Stage-based runner, query planner, global job pool, dedupe, enrichment, embeddings, Quick Match.
- `pipeline_runs` and `pipeline_events`, concurrency, time budget, idempotent stages.
- **Done when:** a simulated 50-user run completes inside 20 minutes with no LLM calls, and a forced mid-run failure resumes cleanly.

### Phase 3: Onboarding and user dashboard (2 weeks)
- Wizard, preferences, matches inbox, tracker, profile, account screens in the new design.
- **Done when:** 5 non-technical friends finish onboarding unaided in under 5 minutes (observed test).

### Phase 4: Company-first sources and health (1.5 weeks, can overlap Phase 3)
- Source adapter contract, then ATS adapters (Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee) after confirming endpoints in each vendor's docs.
- Company registry, CSV import, ATS detector with false-positive checks, user suggestion queue, broken-company handling.
- JSON-LD career-page adapter with `robots.txt` handling, Adzuna, Remotive and Himalayas adapters, optional curated-feed lead importer.
- Filter-before-store rules, health tracking, circuit breakers, source picker badges.
- **Done when:** each adapter has fixture-based tests, killing one adapter does not fail a run, a 300-company seed list verifies at an acceptable rate (measure it), and stored data stays within the size budget in a simulated week.

### Phase 5: AI Review, quotas and notifications (1 week)
- Token budget governor, dynamic quota, model rotation, BYO key with encryption, usage screen.
- Email digests, in-app inbox, notification log, idempotent sends.
- **Done when:** a day of simulated usage stays under the daily token limit, and a user key correctly bypasses the shared budget.

### Phase 6: Admin and analytics (1 week)
- Admin overview, users, invites, platforms, pipeline, LLM usage, infra health, audit log, alerts and watchdog.
- **Done when:** a stopped pipeline, a down platform and 80% token use each trigger an alert in tests.

### Phase 7: Hardening and beta launch (1 week)
- Security review (authorization tests, upload fuzzing, rate limits), cold-start and mobile checks, accessibility pass.
- Privacy page, data export and delete verified.
- Invite the first wave (about 10 users), watch for a week, then release the rest in waves.
- **Done when:** a full week with no missed runs and quota use within budget.

### 12.2 Migrating today's data
The database is already on Supabase, so there is **no hosting migration, only a schema migration**.

0. Take a manual export of the current tables first. The free plan has no automatic backups.
1. Sign in once with Google through Supabase Auth, then set `role=admin` on that user's row.
2. Move your resume text and current preferences into `user_profiles` and `user_preferences`.
3. Map existing `Job` rows into the global pool and create `user_job_matches` rows for user 1 with their current statuses and scores.
4. Keep the old tables for one release as a backup, then drop them.

---

## 13. Manual setup tasks (the agent cannot do these, so follow the steps)

1. **Supabase database (already connected):** in the project dashboard open Connect, copy the **pooler** connection string, and store it as `DATABASE_URL` in Render and GitHub secrets (confirm the current docs on which string suits IPv4 runners). Create a second free project for staging. Take a manual export before Phase 1.
2. **Google sign-in through Supabase:** in Google Cloud Console create a project, set up the OAuth consent screen and create an **OAuth client ID (Web)**. In the Supabase dashboard open Authentication, Providers, Google, enable it, copy the **callback URL** it shows into the Google client's authorized redirect URIs, and paste the Google client ID and secret back into Supabase. Under Authentication, URL Configuration add your Render URL and `http://localhost:8000` as the site and redirect URLs. For basic sign-in scopes only, publish the Google app (leave testing mode) so friends do not need to be added as test users.
3. **Email provider:** create an account, verify a sender domain or address (add the SPF and DKIM records it gives you), create an API key, store it in Render and GitHub secrets.
4. **GitHub dispatch token:** Settings, Developer settings, fine-grained token, repository access limited to this repo, permission Actions: Read and write. Store as `GITHUB_DISPATCH_TOKEN` in Render only.
5. **Groq:** confirm your organization's limits on the console limits page and create the shared key. Document the "get your own key" steps in the in-app guide for users.
6. **First invite codes:** after Phase 1, sign in as admin and generate codes. Release in waves.
7. **Render:** one web service from the repo, build command that builds the frontend, start command `uvicorn main:app`, environment variables from section 9.4.
8. **Company seed list:** build a CSV with columns `name, careers_url, region, industry` (start with 100 companies you or your batch-mates care about, grow to 300-500). Import it from the admin screen after Phase 4 and review the ones marked `unsupported`.
9. **Aggregator key:** create a free Adzuna developer account, copy the app id and key into GitHub secrets, and check its current free quota and supported countries.

---

## 14. Testing strategy

- **Unit:** query planner, dedupe, filters, Quick Match scoring, quota formula, budget governor, key encryption, each adapter against saved HTML and JSON fixtures.
- **Authorization tests:** every endpoint with user A's session requesting user B's resources must return 403 or 404, and a direct database query with user A's Supabase token must return no rows of user B (RLS test).
- **Source tests:** saved JSON fixtures per ATS including the known quirks (HTML-escaped content, epoch timestamps, 200 with zero results, DNS failure), JSON-LD pages with and without markup, and the ATS detector against real careers-page HTML samples.
- **Integration:** wizard to first matches, invite flows, digest generation and idempotent resend, run resume after failure.
- **Load test (Phase 0 and 7):** 50 synthetic users, measure run time, token use, DB size growth, Supabase egress, and the company sweep duration.
- **Failure drills:** database asleep, Groq 429s, platform blocked, email provider down, GitHub run delayed. Each must degrade gracefully, never lose data or double-send.
- **Coverage target:** 80% on backend modules, as in AGENT.md.

---

## 15. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Groq free budget too small for the user count | **High** | Quick Match funnel, dynamic quota, model rotation, BYO key, wave invites, upgrade path to a paid tier |
| Company slugs rot or companies switch ATS | High | Per-company failure tracking, broken queue, re-detect button, regular seed-list review |
| Thin coverage outside tech and startups | High | Aggregator APIs, JSON-LD pages, user suggestions, coverage-by-field tracking, honest onboarding copy |
| Supabase 500 MB fills or the project pauses | Medium | Filter-before-store, 30-day retention, size alert at 350 MB, twice-daily activity plus watchdog, paid tier if needed |
| GitHub schedule delays or drops runs | Medium | `:30` minutes, watchdog, admin run-now |
| Free vendor terms change | Medium | Re-verify limits before each wave, keep adapters and storage portable |
| Emails land in spam | Medium | Verified sender domain, plain digest design, in-app inbox as backup |
| Resume privacy concern | Medium | Delete PDFs, strip contact details before LLM, export and delete controls, privacy notice |
| Scope creep from "any field" | Medium | Ship the generic rubric with a tech-heavy test set first, then add sample resumes from other fields to the test suite |

---

## 16. Success metrics for the beta

| Metric | Target |
|---|---|
| Onboarding completion | at least 80% of invited users |
| Time to first matches after signup | under 1 day (next scheduled run) |
| Weekly active users | at least 60% of onboarded users |
| Matches saved or applied per active user per week | at least 3 |
| Pipeline success (no missed or failed runs) | at least 95% over 4 weeks |
| Daily token use vs. budget | below 80% |
| Source healthy ratio, and verified-company ratio | at least 95% healthy, at least 85% of seed companies verified or deliberately unsupported |
| Median dashboard load after wake-up | under 5 seconds |

---

## 17. Changes to AGENT.md for this upgrade

Add skill roles so the coding agent matches the new work: **Data Engineer** (schema, migrations, pipeline stages), **Security Engineer** (auth, authorization tests, privacy), **UX/Frontend Designer** (wizard and dashboard in the cold-light system), **SRE** (scheduling, watchdog, capacity monitoring). Keep the existing rules: commented code, error handling, README update and a simple explanation after every phase, and a step-by-step guide whenever a manual task is needed (section 13 is the template).

---

## 18. Sources checked on 2026-12-05 and 2026-12-06

- Render free plan limits: https://render.com/docs/free
- Supabase pricing and free plan limits: https://supabase.com/pricing.md
- Supabase free tier summary (third party): https://dev.to/mahdi_benrhouma_fe1c6005/supabase-free-tier-limits-in-2026-what-you-actually-get-and-when-you-will-hit-them-4mhe
- ATS public API comparison (third party, confirm with vendor docs): https://dev.to/chaazee/comparing-the-job-posting-apis-of-greenhouse-lever-ashby-smartrecruiters-and-recruitee-2026-4b60
- Google JobPosting structured data: https://developers.google.com/search/docs/appearance/structured-data/job-posting
- Groq rate limits: https://console.groq.com/docs/rate-limits
- GitHub Actions billing: https://docs.github.com/en/billing/concepts/product-billing/github-actions
- GitHub Actions limits: https://docs.github.com/en/actions/reference/limits
- GitHub scheduled workflows: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows

Figures marked "my calculation" or "estimate" are not vendor statements and must be confirmed in Phase 0.
