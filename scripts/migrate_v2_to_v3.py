"""
scripts/migrate_v2_to_v3.py
---------------------------
Section 12.2 migration script: migrates `jobs_v2_legacy` rows into deduplicated
v3 `jobs` + `user_job_matches` for User 1 (preserving status history).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from db.database import get_db_context
from db.models import Job, Source, User, UserJobMatch

STATUS_MAP = {
    "saved": "new",
    "applied": "applied",
    "rejected": "rejected",
    "not_applied": "rejected",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compute_dedupe_key(title: str, company: str, canonical_url: str) -> str:
    raw = f"{(title or '').strip().lower()}|{(company or '').strip().lower()}|{(canonical_url or '').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:48]


def _parse_dt(val: Any) -> Optional[datetime]:
    if val is None or isinstance(val, datetime):
        return val
    if isinstance(val, str) and val.strip():
        try:
            return datetime.fromisoformat(val.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return None


def migrate_v2_to_v3(
    db: Session,
    user_email: str,
    dry_run: bool = False,
) -> Dict[str, int]:
    """Migrate `jobs_v2_legacy` rows into v3 `jobs` and `user_job_matches` for `user_email`."""
    user = db.query(User).filter(User.email == user_email.strip().lower()).first()
    if user is None:
        raise ValueError(f"Target user '{user_email}' not found in users table. Sign in first.")

    inspector = inspect(db.bind)
    if "jobs_v2_legacy" not in inspector.get_table_names():
        return {"migrated_jobs": 0, "migrated_matches": 0, "skipped_duplicates": 0}

    # Ensure legacy_v2 source exists
    known_sources = {s.key for s in db.query(Source.key).all()}
    if "legacy_v2" not in known_sources:
        db.add(
            Source(
                key="legacy_v2",
                display_name="Legacy v2 Archive",
                kind="feed",
                globally_enabled=False,
                status="down",
                notes="Archived source for v2->v3 migrated rows",
            )
        )
        db.flush()
        known_sources.add("legacy_v2")

    legacy_rows = [
        dict(r._mapping) for r in db.execute(text("SELECT * FROM jobs_v2_legacy"))
    ]

    migrated_jobs = 0
    migrated_matches = 0
    skipped_duplicates = 0

    for row in legacy_rows:
        canonical_url = (row.get("link") or row.get("apply_url") or "").strip()
        if not canonical_url:
            continue

        title = (row.get("title") or "Untitled Role").strip()
        company = (row.get("company") or "Unknown").strip()
        dedupe_key = _compute_dedupe_key(title, company, canonical_url)

        job = db.query(Job).filter(Job.dedupe_key == dedupe_key).first()
        orig_source = (row.get("source") or "legacy_v2").strip().lower()
        source_key = orig_source if orig_source in known_sources else "legacy_v2"

        if job is None:
            now = _utcnow()
            job = Job(
                id=uuid.uuid4(),
                dedupe_key=dedupe_key,
                canonical_url=canonical_url[:1000],
                apply_url=(row.get("apply_url") or canonical_url)[:1000],
                title=title[:255],
                company=company[:255],
                location=(row.get("location") or None),
                remote_flag=(str(row.get("work_mode") or "").lower() == "remote"),
                job_type=(row.get("role_type") or None),
                description=(row.get("description") or "")[:6000] or None,
                posted_at=_parse_dt(row.get("posted_at")),
                first_seen_at=_parse_dt(row.get("scraped_at")) or now,
                last_seen_at=_parse_dt(row.get("updated_at")) or now,
                source_key=source_key,
                sources=[orig_source],
            )
            db.add(job)
            db.flush()
            migrated_jobs += 1

        existing_match = (
            db.query(UserJobMatch)
            .filter(UserJobMatch.user_id == user.id, UserJobMatch.job_id == job.id)
            .first()
        )
        if existing_match is not None:
            skipped_duplicates += 1
            continue

        v2_status = str(row.get("status") or "saved").strip().lower()
        v3_status = STATUS_MAP.get(v2_status, "new")

        match = UserJobMatch(
            id=uuid.uuid4(),
            user_id=user.id,
            job_id=job.id,
            quick_score=float(row.get("semantic_score") or 0.0),
            ai_score=float(row["match_score"]) if row.get("match_score") is not None else None,
            ai_reasoning=row.get("match_reasoning"),
            key_matches=[],
            status=v3_status,
            created_at=_parse_dt(row.get("scraped_at")) or _utcnow(),
        )
        db.add(match)
        migrated_matches += 1

    if dry_run:
        db.rollback()
    else:
        db.commit()

    return {
        "migrated_jobs": migrated_jobs,
        "migrated_matches": migrated_matches,
        "skipped_duplicates": skipped_duplicates,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate v2 legacy jobs into v3 schema for User 1.")
    parser.add_argument("--user-email", required=True, help="Email of User 1 (already signed in)")
    parser.add_argument("--dry-run", action="store_true", help="Validate migration without committing")
    args = parser.parse_args()

    with get_db_context() as db:
        stats = migrate_v2_to_v3(db, user_email=args.user_email, dry_run=args.dry_run)
    print(json.dumps({"dry_run": args.dry_run, **stats}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
