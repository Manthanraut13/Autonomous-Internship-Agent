#!/usr/bin/env python
"""
scripts/load_test.py
--------------------
Phase 0 (T0.7) deterministic 50-user load-test & capacity benchmark harness.

Simulates N synthetic users across diverse tech and non-tech domains against a
synthetic scraped job pool, applies Section 7.3 filter-before-store rules,
benchmarks CPU Quick Match throughput, and validates Section 2.2 / 2.3 capacity
bounds (Groq 200K TPD / 900 tok/review dynamic quota, 80% global stop, 30-day
Supabase storage < 500 MB / 350 MB alert, monthly egress < 5 GB, and 500-company
ATS sweep timing).

Usage:
    python scripts/load_test.py --users 50 --dry-run
    python scripts/load_test.py --users 50 --dry-run --json
    python scripts/load_test.py --users 50 --daily-token-limit 200000 --tokens-per-review 900 --dry-run
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from typing import Any, Dict, List, Optional

try:
    import numpy as np
except ImportError:  # pragma: no cover - fallback when numpy is absent in web-only envs
    np = None  # type: ignore[assignment]

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config.settings import settings  # noqa: E402

DOMAINS: List[Dict[str, Any]] = [
    {
        "name": "AI/ML Engineering",
        "roles": ["ai engineer intern", "ml intern", "data science intern"],
        "skills": ["python", "pytorch", "langchain", "sql", "transformers", "fastapi"],
    },
    {
        "name": "Full-Stack/Backend",
        "roles": ["software engineer intern", "backend intern", "fullstack intern"],
        "skills": ["python", "typescript", "react", "postgresql", "docker", "fastapi"],
    },
    {
        "name": "Product Design/UX",
        "roles": ["product design intern", "ux design intern", "ui designer"],
        "skills": ["figma", "wireframing", "prototyping", "user research", "design systems"],
    },
    {
        "name": "Product Management",
        "roles": ["product management intern", "apm intern", "product analyst"],
        "skills": ["roadmapping", "sql", "analytics", "user interviews", "a/b testing"],
    },
    {
        "name": "Data/Finance",
        "roles": ["financial analyst intern", "business analyst intern", "data analyst"],
        "skills": ["excel", "sql", "financial modeling", "tableau", "python", "valuation"],
    },
    {
        "name": "Marketing/Ops",
        "roles": ["growth marketing intern", "operations intern", "content strategist"],
        "skills": ["seo", "analytics", "copywriting", "crm", "campaign management"],
    },
]

EXPERIENCE_LEVELS = ["intern", "entry"]
REMOTE_MODES = ["remote", "hybrid", "onsite", "any"]
LOCATIONS = ["Bengaluru", "Mumbai", "Delhi NCR", "Hyderabad", "Remote", "London", "San Francisco"]
EARLY_CAREER_TERMS = (
    "intern",
    "internship",
    "trainee",
    "graduate",
    "apprentice",
    "co-op",
    "student",
    "fresher",
    "junior",
    "entry-level",
)


def compute_dynamic_quota(
    *,
    active_users: int,
    daily_token_limit: int,
    tokens_per_review: int,
    max_quota: int,
    reserve_fraction: float = 0.20,
) -> int:
    """Compute Section 2.2 per-user daily AI review quota."""
    usable_tokens = (1.0 - reserve_fraction) * max(0, daily_token_limit)
    denom = max(1, active_users * max(1, tokens_per_review))
    return min(max_quota, max(0, math.floor(usable_tokens / denom)))


def _unit_vector(rng: random.Random, dim: int = 384) -> List[float]:
    vec = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine_dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _generate_synthetic_users(users: int, seed: int = 42) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    result: List[Dict[str, Any]] = []
    for idx in range(users):
        domain = DOMAINS[idx % len(DOMAINS)]
        user_skills = rng.sample(domain["skills"], k=min(4, len(domain["skills"])))
        result.append({
            "user_id": f"user_{idx + 1:03d}",
            "domain": domain["name"],
            "target_roles": list(domain["roles"]),
            "skills": set(user_skills),
            "experience_level": EXPERIENCE_LEVELS[idx % len(EXPERIENCE_LEVELS)],
            "remote_mode": REMOTE_MODES[idx % len(REMOTE_MODES)],
            "location": LOCATIONS[idx % len(LOCATIONS)],
            "embedding": _unit_vector(rng, 384),
        })
    return result


def _generate_raw_jobs(jobs_per_run: int, seed: int = 101) -> List[Dict[str, Any]]:
    """
    Generate a realistic mix of scraped ATS/aggregator postings:
    ~21% early-career / user-relevant openings and ~79% senior/unrelated roles
    that Section 7.3 filter-before-store drops before DB insertion.
    """
    rng = random.Random(seed)
    jobs: List[Dict[str, Any]] = []
    for idx in range(jobs_per_run):
        domain = DOMAINS[idx % len(DOMAINS)]
        # ~20.8% (5/24) are early-career roles matching active-user domains
        is_early = (idx % 24) in (0, 5, 10, 15, 20)
        if is_early:
            title = domain["roles"][idx % len(domain["roles"])].title()
            seniority = "intern" if "intern" in title.lower() else "entry"
        else:
            title = f"Senior Staff {domain['name']} Manager"
            seniority = "senior"

        req_skills = set(rng.sample(domain["skills"], k=min(3, len(domain["skills"]))))
        remote_flag = (idx % 3 == 0)
        desc_text = (
            f"{title} working on {', '.join(sorted(req_skills))}. "
            + ("Build production deliverables and collaborate with mentors. " * 12)
        )[:6000]

        jobs.append({
            "job_id": f"job_{idx + 1:05d}",
            "title": title,
            "domain": domain["name"],
            "seniority": seniority,
            "required_skills": req_skills,
            "location": "Remote" if remote_flag else LOCATIONS[idx % len(LOCATIONS)],
            "remote_flag": remote_flag,
            "description": desc_text,
            "embedding": _unit_vector(rng, 384),
        })
    return jobs


def _passes_filter_before_store(job: Dict[str, Any], active_role_terms: set[str]) -> bool:
    """Section 7.3 predicate: early-career OR matches >= 1 active user's role/field."""
    title_lower = job["title"].lower()
    if any(term in title_lower for term in EARLY_CAREER_TERMS):
        return True
    return any(role in title_lower for role in active_role_terms)


def run_simulation(
    *,
    users: int = 50,
    jobs_per_run: int = 1200,
    top_n: int = 40,
    daily_token_limit: Optional[int] = None,
    tokens_per_review: Optional[int] = None,
    max_quota: Optional[int] = None,
    models: int = 1,
    companies: int = 500,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Run the deterministic Phase 0 multi-user capacity & cost simulation.

    Purely in-memory (safe for --dry-run and CI tests; never writes to DB).
    """
    eff_daily_limit = (
        settings.groq_daily_token_limit if daily_token_limit is None else daily_token_limit
    )
    eff_tokens_per_review = (
        settings.tokens_per_review_est if tokens_per_review is None else tokens_per_review
    )
    eff_max_quota = (
        settings.max_daily_ai_reviews_per_user if max_quota is None else max_quota
    )
    eff_models = max(1, models)

    synthetic_users = _generate_synthetic_users(users, seed=seed)
    raw_jobs = _generate_raw_jobs(jobs_per_run, seed=seed + 59)

    active_role_terms = {
        role.lower() for u in synthetic_users for role in u["target_roles"]
    }
    kept_jobs = [j for j in raw_jobs if _passes_filter_before_store(j, active_role_terms)]
    dropped_jobs_count = len(raw_jobs) - len(kept_jobs)

    # Benchmark CPU Quick Match (Stage 3): vectorized cosine when numpy is present
    t0 = time.perf_counter()
    total_pairs_evaluated = len(synthetic_users) * len(kept_jobs)
    total_matches_created = 0

    if np is not None and kept_jobs and synthetic_users:
        user_mat = np.asarray([u["embedding"] for u in synthetic_users], dtype=np.float32)
        job_mat = np.asarray([j["embedding"] for j in kept_jobs], dtype=np.float32)
        sim_matrix = user_mat @ job_mat.T  # shape (users, kept_jobs)
    else:
        sim_matrix = None

    for u_idx, user in enumerate(synthetic_users):
        scored_for_user: List[float] = []
        for j_idx, job in enumerate(kept_jobs):
            # Hard filter: level compatibility
            if user["experience_level"] == "intern" and job["seniority"] == "senior":
                continue
            # Hard filter: remote preference
            if user["remote_mode"] == "remote" and not job["remote_flag"]:
                continue

            if sim_matrix is not None:
                cos = float(sim_matrix[u_idx, j_idx])
            else:
                cos = _cosine_dot(user["embedding"], job["embedding"])

            skill_overlap = len(user["skills"] & job["required_skills"]) / max(
                1, len(job["required_skills"])
            )
            quick_score = max(0.0, min(100.0, 50.0 * ((cos + 1.0) / 2.0) + 50.0 * skill_overlap))
            scored_for_user.append(quick_score)

        scored_for_user.sort(reverse=True)
        total_matches_created += min(top_n, len(scored_for_user))

    quick_match_elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    # Section 2.2 Groq token budget math
    effective_total_daily_limit = eff_daily_limit * eff_models
    dynamic_quota = compute_dynamic_quota(
        active_users=users,
        daily_token_limit=effective_total_daily_limit,
        tokens_per_review=eff_tokens_per_review,
        max_quota=eff_max_quota,
    )
    global_stop_tokens = int(0.80 * effective_total_daily_limit)
    reserve_tokens = effective_total_daily_limit - global_stop_tokens
    shared_daily_reviews = users * dynamic_quota
    shared_daily_tokens = shared_daily_reviews * eff_tokens_per_review

    quota_matrix: List[Dict[str, Any]] = []
    for k in (1, 3, 4, 5, 10, 20):
        reviews = users * k
        tokens_needed = reviews * eff_tokens_per_review
        pct_single = round((tokens_needed / max(1, eff_daily_limit)) * 100.0, 1)
        quota_matrix.append({
            "quota_per_user": k,
            "reviews_per_day": reviews,
            "tokens_per_day": tokens_needed,
            "pct_of_single_model_limit": pct_single,
            "fits_within_80pct_single_model": tokens_needed <= int(0.80 * eff_daily_limit),
            "models_needed_at_80pct": math.ceil(tokens_needed / max(1, int(0.80 * eff_daily_limit))),
        })

    # Section 2.3 30-day Supabase storage projection (500 MB cap, 350 MB alert)
    daily_kept_jobs = len(kept_jobs) * 2  # morning + evening runs
    stored_jobs_30d = daily_kept_jobs * 30
    jobs_table_bytes = stored_jobs_30d * 8_000
    embeddings_bytes = stored_jobs_30d * (384 * 4 + 200)
    matches_bytes = users * top_n * 30 * 500
    events_users_indexes_bytes = (
        (14 * 2 * users * 1_500)
        + (users * 10_000)
        + (companies * 2_000)
        + int(0.25 * (jobs_table_bytes + embeddings_bytes + matches_bytes))
    )
    total_db_bytes = (
        jobs_table_bytes + embeddings_bytes + matches_bytes + events_users_indexes_bytes
    )
    projected_db_mb_30d = round(total_db_bytes / (1024 * 1024), 2)

    # Section 2.3 Monthly Supabase egress projection (5 GB/month uncached limit)
    worker_egress_mb_30d = round(daily_kept_jobs * 30 * 0.04, 2)  # ~40 KB incremental read/job/month
    dashboard_egress_mb_30d = round(users * 0.2 * 30, 2)          # ~200 KB/active user/day
    projected_egress_gb_30d = round(
        (worker_egress_mb_30d + dashboard_egress_mb_30d) / 1024.0, 3
    )

    # Section 7.6 500-company ATS sweep & GH Actions monthly budget
    ats_hosts = 5
    companies_per_host = companies / ats_hosts
    company_sweep_seconds = round(companies_per_host * 1.15, 1)  # ~1 req/s/host + jitter
    review_minutes_per_run = (shared_daily_reviews / 2.0) / 25.0  # 2 runs/day @ ~25 RPM
    estimated_run_minutes = round((company_sweep_seconds / 60.0) + 3.0 + review_minutes_per_run, 1)
    estimated_gh_minutes_30d = round(estimated_run_minutes * 2 * 30, 1)

    return {
        "config": {
            "users": users,
            "jobs_per_run": jobs_per_run,
            "top_n": top_n,
            "daily_token_limit_per_model": eff_daily_limit,
            "models": eff_models,
            "effective_daily_token_limit": effective_total_daily_limit,
            "tokens_per_review_est": eff_tokens_per_review,
            "max_daily_ai_reviews_per_user": eff_max_quota,
            "companies": companies,
        },
        "ingest_filter": {
            "raw_jobs_per_run": len(raw_jobs),
            "kept_jobs_per_run": len(kept_jobs),
            "dropped_jobs_per_run": dropped_jobs_count,
            "kept_ratio": round(len(kept_jobs) / max(1, len(raw_jobs)), 4),
            "daily_kept_jobs": daily_kept_jobs,
        },
        "quick_match_benchmark": {
            "pairs_evaluated": total_pairs_evaluated,
            "matches_created": total_matches_created,
            "elapsed_ms": quick_match_elapsed_ms,
            "numpy_accelerated": np is not None,
        },
        "token_budget": {
            "dynamic_quota": dynamic_quota,
            "shared_daily_reviews": shared_daily_reviews,
            "shared_daily_tokens": shared_daily_tokens,
            "global_stop_tokens": global_stop_tokens,
            "reserve_tokens": reserve_tokens,
            "fits_budget": shared_daily_tokens <= global_stop_tokens,
            "quota_matrix": quota_matrix,
        },
        "storage_projection": {
            "stored_jobs_30d": stored_jobs_30d,
            "jobs_mb": round(jobs_table_bytes / (1024 * 1024), 2),
            "embeddings_mb": round(embeddings_bytes / (1024 * 1024), 2),
            "matches_mb": round(matches_bytes / (1024 * 1024), 2),
            "overhead_mb": round(events_users_indexes_bytes / (1024 * 1024), 2),
            "projected_db_mb_30d": projected_db_mb_30d,
            "alert_threshold_mb": 350.0,
            "hard_cap_mb": 500.0,
            "within_alert_threshold": projected_db_mb_30d < 350.0,
            "within_hard_cap": projected_db_mb_30d < 500.0,
        },
        "egress_and_runtime": {
            "projected_egress_gb_30d": projected_egress_gb_30d,
            "monthly_egress_cap_gb": 5.0,
            "within_egress_cap": projected_egress_gb_30d < 5.0,
            "company_sweep_seconds": company_sweep_seconds,
            "estimated_run_minutes": estimated_run_minutes,
            "estimated_gh_minutes_30d": estimated_gh_minutes_30d,
            "gh_private_limit_minutes": 2000,
        },
    }


def _print_human_report(report: Dict[str, Any]) -> None:
    cfg = report["config"]
    ing = report["ingest_filter"]
    qm = report["quick_match_benchmark"]
    tok = report["token_budget"]
    db = report["storage_projection"]
    eg = report["egress_and_runtime"]

    print("=" * 72)
    print("  Autonomous Internship Agent v3 — Phase 0 Load & Capacity Benchmark")
    print("=" * 72)
    print(
        f"Users: {cfg['users']} | Raw jobs/run: {cfg['jobs_per_run']} | "
        f"Top-N: {cfg['top_n']} | Companies: {cfg['companies']}"
    )
    print(
        f"Filter-Before-Store (§7.3): kept {ing['kept_jobs_per_run']}/{ing['raw_jobs_per_run']} "
        f"({ing['kept_ratio'] * 100:.1f}%) -> {ing['daily_kept_jobs']} stored jobs/day"
    )
    print(
        f"CPU Quick Match (§2.2): {qm['pairs_evaluated']} pairs -> {qm['matches_created']} matches "
        f"in {qm['elapsed_ms']} ms (numpy={qm['numpy_accelerated']})"
    )
    print("-" * 72)
    print(
        f"Groq Budget (§2.2): limit={cfg['effective_daily_token_limit']:,} TPD "
        f"({cfg['models']} model(s)), est={cfg['tokens_per_review_est']} tok/review"
    )
    print(
        f"  Dynamic Quota K = {tok['dynamic_quota']} reviews/user/day | "
        f"Shared usage = {tok['shared_daily_reviews']} reviews = {tok['shared_daily_tokens']:,} tokens "
        f"(80% stop = {tok['global_stop_tokens']:,}, 20% reserve = {tok['reserve_tokens']:,})"
    )
    print("  Quota Sweep:")
    for row in tok["quota_matrix"]:
        status = "OK" if row["fits_within_80pct_single_model"] else f"OVER ({row['models_needed_at_80pct']}x models)"
        print(
            f"    K={row['quota_per_user']:>2}: {row['reviews_per_day']:>4} reviews/day | "
            f"{row['tokens_per_day']:>9,} tok/day ({row['pct_of_single_model_limit']:>5.1f}% of 1x limit) [{status}]"
        )
    print("-" * 72)
    print(
        f"30-Day Supabase DB (§2.3): {db['projected_db_mb_30d']} MB "
        f"(jobs={db['jobs_mb']} MB, emb={db['embeddings_mb']} MB, matches={db['matches_mb']} MB, "
        f"overhead={db['overhead_mb']} MB) vs 350 MB alert / 500 MB cap"
    )
    print(
        f"Monthly Supabase Egress (§2.3): {eg['projected_egress_gb_30d']} GB / {eg['monthly_egress_cap_gb']} GB cap"
    )
    print(
        f"500-Company Sweep (§7.6): ~{eg['company_sweep_seconds']}s | "
        f"Est. run ~{eg['estimated_run_minutes']} min | "
        f"Est. 30-day GH Actions ~{eg['estimated_gh_minutes_30d']} / {eg['gh_private_limit_minutes']} min"
    )
    print("=" * 72)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 0 50-user load-test and capacity benchmark harness (Section 2.2/2.3)."
    )
    parser.add_argument("--users", type=int, default=50, help="Number of synthetic users (default: 50)")
    parser.add_argument("--jobs-per-run", type=int, default=1200, help="Raw scraped jobs per run (default: 1200)")
    parser.add_argument("--top-n", type=int, default=40, help="Top Quick Match shortlist per user (default: 40)")
    parser.add_argument(
        "--daily-token-limit",
        type=int,
        default=settings.groq_daily_token_limit,
        help=f"Groq daily token limit per model (default: {settings.groq_daily_token_limit})",
    )
    parser.add_argument(
        "--tokens-per-review",
        type=int,
        default=settings.tokens_per_review_est,
        help=f"Estimated tokens per AI review (default: {settings.tokens_per_review_est})",
    )
    parser.add_argument(
        "--max-quota",
        type=int,
        default=settings.max_daily_ai_reviews_per_user,
        help=f"Max daily AI reviews per user cap (default: {settings.max_daily_ai_reviews_per_user})",
    )
    parser.add_argument("--models", type=int, default=1, help="Number of rotated models in cascade (default: 1)")
    parser.add_argument("--companies", type=int, default=500, help="Verified company count for sweep estimate (default: 500)")
    parser.add_argument("--dry-run", action="store_true", help="Run purely in-memory without touching any database")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    args = parser.parse_args(argv)

    if not args.dry_run:
        # Phase 0 harness operates purely synthetically until Phase 1/2 tables exist.
        print("[load_test] Running in synthetic dry-run simulation mode (Phase 0).", file=sys.stderr)

    report = run_simulation(
        users=args.users,
        jobs_per_run=args.jobs_per_run,
        top_n=args.top_n,
        daily_token_limit=args.daily_token_limit,
        tokens_per_review=args.tokens_per_review,
        max_quota=args.max_quota,
        models=args.models,
        companies=args.companies,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_human_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
