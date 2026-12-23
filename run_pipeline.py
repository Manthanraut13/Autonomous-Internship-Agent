"""
run_pipeline.py
---------------
CLI entrypoint for the decoupled 5-stage multi-user pipeline:
    prepare -> ingest -> enrich -> match -> review -> notify -> retention (or `all`).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from tools.log_filter import SecretRedactingFilter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger().addFilter(SecretRedactingFilter())
logger = logging.getLogger(__name__)


def run_cli(
    stage: str = "all",
    sources: Optional[List[str]] = None,
    run_id: Optional[str] = None,
    trigger: str = "cron",
    time_budget_mins: float = 35.0,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute one or all stages of the v3 pipeline."""
    from db.database import get_db_context, init_db
    from pipeline.run_manager import WallClockBudget, finish_run, load_or_start_run

    init_db()
    gh_run_url = None
    if os.environ.get("GITHUB_SERVER_URL") and os.environ.get("GITHUB_REPOSITORY") and os.environ.get("GITHUB_RUN_ID"):
        gh_run_url = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"

    summary: Dict[str, Any] = {"stage": stage, "dry_run": dry_run}

    with get_db_context() as db:
        run_obj = load_or_start_run(db, run_id=run_id, trigger=trigger, gh_run_url=gh_run_url)
        active_run_id = run_obj.id
        summary["run_id"] = str(active_run_id)
        budget = WallClockBudget(started_at=run_obj.started_at, target_mins=20.0, hard_cap_mins=time_budget_mins)

        if stage == "prepare":
            gh_out = os.environ.get("GITHUB_OUTPUT")
            if gh_out:
                with open(gh_out, "a", encoding="utf-8") as fh:
                    fh.write(f"run_id={active_run_id}\n")
            return summary

        try:
            if stage in ("ingest", "all"):
                from pipeline.ingest import run_ingest

                summary["ingest"] = run_ingest(db, active_run_id, target_sources=sources, dry_run=dry_run)
            if stage in ("enrich", "all") and not budget.should_stop_hard():
                from pipeline.enrich import run_enrich

                summary["enrich"] = run_enrich(db, active_run_id)
            if stage in ("match", "all") and not budget.should_stop_hard():
                from pipeline.match import run_match

                summary["match"] = run_match(db, active_run_id)
            if stage in ("review", "all") and not budget.should_stop_hard():
                from pipeline.review import run_review

                summary["review"] = run_review(db, active_run_id, budget=budget)
            if stage in ("notify", "all"):
                from pipeline.notify import run_notify

                summary["notify"] = run_notify(db, active_run_id, budget=budget, dry_run=dry_run)
            if stage in ("retention", "all") and not dry_run:
                from pipeline.retention import run_retention

                summary["retention"] = run_retention(db)

            final_status = "partial" if budget.should_stop_hard() else "completed"
            if stage == "all" or stage in ("notify", "retention"):
                finish_run(db, active_run_id, status=final_status, stage=stage, stats=summary)
            summary["status"] = final_status
        except Exception as exc:
            logger.error("Pipeline stage '%s' failed: %s", stage, exc, exc_info=True)
            finish_run(db, active_run_id, status="failed", stage=stage, stats={"error": str(exc)})
            raise

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Autonomous Internship Agent v3 Pipeline CLI")
    parser.add_argument(
        "--stage",
        choices=["prepare", "ingest", "enrich", "match", "review", "notify", "retention", "all"],
        default="all",
    )
    parser.add_argument("--sources", default="", help="Comma-separated source keys for ingest")
    parser.add_argument("--run-id", default=None, help="Existing pipeline_runs UUID")
    parser.add_argument("--trigger", choices=["cron", "manual"], default="cron")
    parser.add_argument("--time-budget-mins", type=float, default=35.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    src_list = [s.strip() for s in args.sources.split(",") if s.strip()] or None
    result = run_cli(
        stage=args.stage,
        sources=src_list,
        run_id=args.run_id,
        trigger=args.trigger,
        time_budget_mins=args.time_budget_mins,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
