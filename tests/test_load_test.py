"""
Phase 0 tests for scripts/load_test.py 50-user capacity & cost benchmark (T0.7).
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.load_test import compute_dynamic_quota, main as load_test_main, run_simulation


def test_dynamic_quota_formula_matches_section_2_2():
    # 50 users, 200K TPD, 900 tok/review, 20% reserve -> floor(160,000 / 45,000) = 3
    assert compute_dynamic_quota(
        active_users=50,
        daily_token_limit=200_000,
        tokens_per_review=900,
        max_quota=20,
    ) == 3

    # 10 users -> floor(160,000 / 9,000) = 17
    assert compute_dynamic_quota(
        active_users=10,
        daily_token_limit=200_000,
        tokens_per_review=900,
        max_quota=20,
    ) == 17

    # 1 user -> capped at max_quota=20
    assert compute_dynamic_quota(
        active_users=1,
        daily_token_limit=200_000,
        tokens_per_review=900,
        max_quota=20,
    ) == 20


def test_run_simulation_50_users_meets_capacity_bounds():
    report = run_simulation(
        users=50,
        jobs_per_run=1200,
        top_n=40,
        daily_token_limit=200_000,
        tokens_per_review=900,
        max_quota=20,
        models=1,
        companies=500,
    )

    assert report["ingest_filter"]["kept_jobs_per_run"] > 0
    assert report["ingest_filter"]["dropped_jobs_per_run"] > 0
    assert report["quick_match_benchmark"]["pairs_evaluated"] == 50 * report["ingest_filter"]["kept_jobs_per_run"]
    assert report["quick_match_benchmark"]["matches_created"] > 0

    tok = report["token_budget"]
    assert tok["dynamic_quota"] == 3
    assert tok["shared_daily_reviews"] == 150
    assert tok["shared_daily_tokens"] == 135_000
    assert tok["global_stop_tokens"] == 160_000
    assert tok["reserve_tokens"] == 40_000
    assert tok["fits_budget"] is True

    db = report["storage_projection"]
    assert db["within_hard_cap"] is True
    assert db["projected_db_mb_30d"] < 500.0
    assert db["within_alert_threshold"] is True

    eg = report["egress_and_runtime"]
    assert eg["within_egress_cap"] is True
    assert eg["projected_egress_gb_30d"] < 5.0
    assert eg["company_sweep_seconds"] > 0


def test_run_simulation_multi_model_increases_quota():
    report = run_simulation(
        users=50,
        daily_token_limit=200_000,
        tokens_per_review=900,
        max_quota=20,
        models=3,
    )
    # 3 models -> 600K TPD -> floor(480,000 / 45,000) = 10
    assert report["token_budget"]["dynamic_quota"] == 10


def test_load_test_cli_dry_run_json(capsys):
    exit_code = load_test_main(["--users", "50", "--dry-run", "--json"])
    assert exit_code == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["config"]["users"] == 50
    assert parsed["token_budget"]["dynamic_quota"] == 3
