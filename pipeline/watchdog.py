"""
pipeline/watchdog.py
--------------------
Phase 6 SRE watchdog & alerting (§9.3, §12):
- Missed-run check: alerts if last successful PipelineRun is > 26 hours old.
- Down-source check: alerts if any globally enabled Source has `status == 'down'`.
- Token budget check: alerts if shared-key Groq usage reaches >= 80% of daily limit.
- DB size check: alerts if Postgres DB size reaches >= 350 MB (of 500 MB cap).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from config.settings import settings
from db.models import AuditLog, PipelineRun, Source
from pipeline.quota import SHARED_BUDGET_CAP_RATIO, get_shared_tokens_used_today, ist_today
from tools.digest_mailer import send_digest_email

logger = logging.getLogger(__name__)

MISSED_RUN_THRESHOLD_HOURS = 26
DB_SIZE_ALERT_MB = 350.0
DB_SIZE_LIMIT_MB = 500.0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_postgres_db_size_mb(db: Session) -> Optional[float]:
    """Return current database size in MB on Postgres, or None on SQLite/error."""
    try:
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            return None
        bytes_val = db.execute(text("SELECT pg_database_size(current_database())")).scalar()
        if bytes_val is None:
            return None
        return round(float(bytes_val) / (1024.0 * 1024.0), 2)
    except Exception as exc:
        logger.debug("Could not query Postgres DB size: %s", exc)
        return None


def evaluate_alerts(db: Session, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Evaluate missed-run, down-source, 80% token budget, and DB size alerts."""
    current = now or _utcnow()
    alerts: List[Dict[str, Any]] = []

    # 1. Missed-run check (> 26 hours since last successful PipelineRun)
    last_success = (
        db.query(PipelineRun)
        .filter(PipelineRun.status.in_(["success", "partial"]))
        .order_by(PipelineRun.finished_at.desc().nullslast(), PipelineRun.started_at.desc())
        .first()
    )
    last_success_at = (
        (last_success.finished_at or last_success.started_at) if last_success else None
    )
    hours_since: Optional[float] = None
    if last_success_at is not None:
        hours_since = round((current - last_success_at).total_seconds() / 3600.0, 1)

    total_runs = db.query(PipelineRun).count()
    if (last_success_at is None and total_runs > 0) or (
        hours_since is not None and hours_since > MISSED_RUN_THRESHOLD_HOURS
    ):
        alerts.append(
            {
                "code": "missed_run",
                "severity": "critical",
                "title": "Pipeline missed scheduled run",
                "detail": (
                    f"Last successful run was {hours_since}h ago (threshold {MISSED_RUN_THRESHOLD_HOURS}h)."
                    if hours_since is not None
                    else "No successful pipeline runs recorded yet."
                ),
            }
        )

    # 2. Down-source check
    down_sources = (
        db.query(Source)
        .filter(Source.globally_enabled.is_(True), Source.status == "down", Source.key != "legacy_v2")
        .all()
    )
    for src in down_sources:
        alerts.append(
            {
                "code": "source_down",
                "severity": "critical",
                "title": f"Source down: {src.display_name}",
                "detail": f"'{src.key}' tripped circuit breaker after {src.consecutive_failures} failures.",
                "source_key": src.key,
            }
        )

    # 3. 80% token budget check
    today = ist_today()
    daily_limit = int(settings.groq_daily_token_limit or 200_000)
    shared_used = get_shared_tokens_used_today(db, date_ist=today)
    token_pct = round((shared_used / float(daily_limit)) * 100.0, 1) if daily_limit > 0 else 0.0
    if daily_limit > 0 and shared_used >= int(daily_limit * SHARED_BUDGET_CAP_RATIO):
        alerts.append(
            {
                "code": "token_budget_80",
                "severity": "warning",
                "title": "Shared Groq token budget >= 80%",
                "detail": f"Shared usage today is {shared_used:,} / {daily_limit:,} tokens ({token_pct}%).",
            }
        )

    # 4. DB size >= 350 MB check
    db_size_mb = get_postgres_db_size_mb(db)
    if db_size_mb is not None and db_size_mb >= DB_SIZE_ALERT_MB:
        alerts.append(
            {
                "code": "db_size_high",
                "severity": "warning",
                "title": "Supabase database approaching 500 MB cap",
                "detail": f"Current database size is {db_size_mb} MB (alert threshold {DB_SIZE_ALERT_MB} MB).",
            }
        )

    return {
        "alerts": alerts,
        "metrics": {
            "last_success_at": last_success_at.isoformat() if last_success_at else None,
            "hours_since_last_success": hours_since,
            "missed_run_threshold_hours": MISSED_RUN_THRESHOLD_HOURS,
            "down_sources": [s.key for s in down_sources],
            "shared_tokens_used_today": shared_used,
            "shared_token_limit": daily_limit,
            "shared_token_pct": token_pct,
            "db_size_mb": db_size_mb,
            "db_size_alert_mb": DB_SIZE_ALERT_MB,
            "db_size_limit_mb": DB_SIZE_LIMIT_MB,
        },
    }


def _admin_emails_list() -> List[str]:
    raw = getattr(settings, "admin_emails", None) or []
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    return [str(e).strip().lower() for e in items if str(e).strip() and "@" in str(e)]


def run_watchdog(db: Session, *, notify_admin: bool = True) -> Dict[str, Any]:
    """Run watchdog checks and email admins if new alerts are active."""
    report = evaluate_alerts(db)
    alerts = report["alerts"]
    emailed = 0

    if notify_admin and alerts:
        recipients = _admin_emails_list()
        if recipients:
            subject = f"[Internship Agent Alert] {len(alerts)} active infra/pipeline alert(s)"
            lines = [f"- [{a['severity'].upper()}] {a['title']}: {a['detail']}" for a in alerts]
            text_body = "Active watchdog alerts:\n\n" + "\n".join(lines) + "\n"
            html_items = "".join(
                f"<li><strong>[{a['severity'].upper()}] {a['title']}</strong>: {a['detail']}</li>"
                for a in alerts
            )
            html_body = f"<html><body><h3>Active Watchdog Alerts</h3><ul>{html_items}</ul></body></html>"
            for email in recipients:
                st, err = send_digest_email(email, subject, html_body, text_body)
                if st == "sent":
                    emailed += 1
                elif err:
                    logger.warning("Watchdog email to %s failed: %s", email, err)

        db.add(
            AuditLog(
                id=uuid.uuid4(),
                actor_id=None,
                action="watchdog.alerts",
                target="system",
                meta={"alert_codes": [a["code"] for a in alerts], "emailed": emailed},
            )
        )
        db.commit()

    report["emailed"] = emailed
    return report


if __name__ == "__main__":
    from db.database import SessionLocal

    session = SessionLocal()
    try:
        out = run_watchdog(session)
        logger.info("Watchdog completed: %d alert(s), %d email(s) sent", len(out["alerts"]), out["emailed"])
    finally:
        session.close()
