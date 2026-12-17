"""
pipeline/run_manager.py
-----------------------
Manages `pipeline_runs` lifecycle, `pipeline_events` logging, and wall-clock
time budgets (20 min soft target, 35 min hard cap).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from db.models import PipelineEvent, PipelineRun


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass
class WallClockBudget:
    """Tracks elapsed runtime against soft target and hard stop limits."""

    started_at: datetime
    target_mins: float = 20.0
    hard_cap_mins: float = 35.0

    def elapsed_mins(self) -> float:
        return (utcnow() - self.started_at).total_seconds() / 60.0

    def should_stop_soft(self) -> bool:
        return self.elapsed_mins() >= self.target_mins

    def should_stop_hard(self) -> bool:
        return self.elapsed_mins() >= self.hard_cap_mins


def start_run(
    db: Session,
    trigger: str = "cron",
    gh_run_url: Optional[str] = None,
) -> PipelineRun:
    """Create a new `pipeline_runs` row with status='running'."""
    run = PipelineRun(
        id=uuid.uuid4(),
        trigger=trigger if trigger in ("cron", "manual") else "manual",
        started_at=utcnow(),
        status="running",
        stage="prepare",
        stats={},
        gh_run_url=gh_run_url,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def load_or_start_run(
    db: Session,
    run_id: Optional[str] = None,
    trigger: str = "cron",
    gh_run_url: Optional[str] = None,
) -> PipelineRun:
    """Load an existing `PipelineRun` by UUID string, or create a new one."""
    if run_id:
        parsed = uuid.UUID(str(run_id))
        existing = db.query(PipelineRun).filter(PipelineRun.id == parsed).first()
        if existing is not None:
            return existing
    return start_run(db, trigger=trigger, gh_run_url=gh_run_url)


def log_event(
    db: Session,
    run_id: uuid.UUID,
    level: str,
    stage: str,
    message: str,
    platform: Optional[str] = None,
) -> None:
    """Append a structured event row to `pipeline_events`."""
    ev = PipelineEvent(
        run_id=run_id,
        ts=utcnow(),
        level=level.upper()[:20],
        stage=stage[:30] if stage else None,
        message=message,
        platform=platform[:64] if platform else None,
    )
    db.add(ev)
    db.commit()


def finish_run(
    db: Session,
    run_id: uuid.UUID,
    status: str = "completed",
    stage: Optional[str] = None,
    stats: Optional[Dict[str, Any]] = None,
) -> Optional[PipelineRun]:
    """Finalize a `pipeline_runs` row with status, finished_at, and merged stats."""
    run = db.query(PipelineRun).filter(PipelineRun.id == run_id).first()
    if run is None:
        return None
    run.status = status
    run.finished_at = utcnow()
    if stage:
        run.stage = stage
    if stats:
        merged = dict(run.stats or {})
        merged.update(stats)
        run.stats = merged
    db.commit()
    db.refresh(run)
    return run
