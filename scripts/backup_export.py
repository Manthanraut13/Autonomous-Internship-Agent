"""
scripts/backup_export.py
------------------------
Phase 7 nightly backup export & restore utility (§9.3).
Exports user-facing tables (`users`, `user_profiles`, `user_preferences`,
`companies`, `jobs`, `user_job_matches`) to JSON, explicitly excluding
`user_api_keys` secrets, and provides an idempotent `restore_backup_json()`.
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from db.models import Company, Job, User, UserJobMatch, UserPreference, UserProfile


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _parse_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def export_backup_json(db: Session) -> Dict[str, Any]:
    """Export core multi-user tables to a JSON-serializable dict (no secrets)."""
    users = [
        {
            "id": str(u.id),
            "email": u.email,
            "name": u.name,
            "role": u.role,
            "status": u.status,
            "onboarding_step": u.onboarding_step,
            "created_at": _iso(u.created_at),
            "privacy_accepted_at": _iso(u.privacy_accepted_at),
        }
        for u in db.query(User).all()
    ]
    profiles = [
        {
            "user_id": str(p.user_id),
            "resume_text": p.resume_text,
            "resume_hash": p.resume_hash,
            "headline": p.headline,
            "skills": p.skills or [],
            "education": p.education or [],
            "experience": p.experience or [],
            "experience_level": p.experience_level,
            "profile_digest": p.profile_digest,
        }
        for p in db.query(UserProfile).all()
    ]
    preferences = [
        {
            "user_id": str(pr.user_id),
            "job_types": pr.job_types or [],
            "target_roles": pr.target_roles or [],
            "fields": pr.fields or [],
            "include_keywords": pr.include_keywords or [],
            "exclude_keywords": pr.exclude_keywords or [],
            "exclude_companies": pr.exclude_companies or [],
            "locations": pr.locations or [],
            "remote_mode": pr.remote_mode,
            "min_stipend": pr.min_stipend,
            "max_age_days": pr.max_age_days,
            "min_quick_score": pr.min_quick_score,
            "enabled_sources": pr.enabled_sources or [],
            "watchlist_company_ids": pr.watchlist_company_ids or [],
            "muted_company_ids": pr.muted_company_ids or [],
            "digest_mode": pr.digest_mode,
        }
        for pr in db.query(UserPreference).all()
    ]
    companies = [
        {
            "id": str(c.id),
            "name": c.name,
            "domain": c.domain,
            "careers_url": c.careers_url,
            "ats_type": c.ats_type,
            "ats_slug": c.ats_slug,
            "status": c.status,
            "added_by": c.added_by,
            "tags": c.tags or [],
        }
        for c in db.query(Company).all()
    ]
    jobs = [
        {
            "id": str(j.id),
            "dedupe_key": j.dedupe_key,
            "canonical_url": j.canonical_url,
            "apply_url": j.apply_url,
            "title": j.title,
            "company": j.company,
            "company_id": str(j.company_id) if j.company_id else None,
            "location": j.location,
            "remote_flag": j.remote_flag,
            "job_type": j.job_type,
            "description": j.description,
            "posted_at": _iso(j.posted_at),
            "source_key": j.source_key,
            "sources": j.sources or [],
        }
        for j in db.query(Job).all()
    ]
    matches = [
        {
            "id": str(m.id),
            "user_id": str(m.user_id),
            "job_id": str(m.job_id),
            "quick_score": m.quick_score,
            "ai_score": m.ai_score,
            "ai_reasoning": m.ai_reasoning,
            "key_matches": m.key_matches or [],
            "status": m.status,
            "created_at": _iso(m.created_at),
        }
        for m in db.query(UserJobMatch).all()
    ]
    return {
        "exported_at": _iso(datetime.now(timezone.utc).replace(tzinfo=None)),
        "version": "v3",
        "users": users,
        "user_profiles": profiles,
        "user_preferences": preferences,
        "companies": companies,
        "jobs": jobs,
        "user_job_matches": matches,
    }


def restore_backup_json(db: Session, payload: Dict[str, Any]) -> Dict[str, int]:
    """Idempotently restore exported backup records into `db`."""
    counts = {"users": 0, "companies": 0, "jobs": 0, "matches": 0}

    for row in payload.get("users") or []:
        uid = uuid.UUID(row["id"])
        if db.query(User).filter(User.id == uid).first() is None:
            db.add(
                User(
                    id=uid,
                    email=row["email"],
                    name=row.get("name"),
                    role=row.get("role", "user"),
                    status=row.get("status", "active"),
                    onboarding_step=int(row.get("onboarding_step") or 0),
                    created_at=_parse_dt(row.get("created_at")),
                    privacy_accepted_at=_parse_dt(row.get("privacy_accepted_at")),
                )
            )
            counts["users"] += 1
    db.flush()

    for row in payload.get("user_profiles") or []:
        uid = uuid.UUID(row["user_id"])
        if db.query(UserProfile).filter(UserProfile.user_id == uid).first() is None:
            db.add(
                UserProfile(
                    user_id=uid,
                    resume_text=row.get("resume_text"),
                    resume_hash=row.get("resume_hash"),
                    headline=row.get("headline"),
                    skills=row.get("skills") or [],
                    education=row.get("education") or [],
                    experience=row.get("experience") or [],
                    experience_level=row.get("experience_level", "intern"),
                    profile_digest=row.get("profile_digest"),
                )
            )

    for row in payload.get("user_preferences") or []:
        uid = uuid.UUID(row["user_id"])
        if db.query(UserPreference).filter(UserPreference.user_id == uid).first() is None:
            db.add(
                UserPreference(
                    user_id=uid,
                    job_types=row.get("job_types") or [],
                    target_roles=row.get("target_roles") or [],
                    fields=row.get("fields") or [],
                    include_keywords=row.get("include_keywords") or [],
                    exclude_keywords=row.get("exclude_keywords") or [],
                    exclude_companies=row.get("exclude_companies") or [],
                    locations=row.get("locations") or [],
                    remote_mode=row.get("remote_mode", "any"),
                    min_stipend=row.get("min_stipend"),
                    max_age_days=int(row.get("max_age_days") or 7),
                    min_quick_score=float(row.get("min_quick_score") or 40.0),
                    enabled_sources=row.get("enabled_sources") or [],
                    watchlist_company_ids=row.get("watchlist_company_ids") or [],
                    muted_company_ids=row.get("muted_company_ids") or [],
                    digest_mode=row.get("digest_mode", "both"),
                )
            )

    for row in payload.get("companies") or []:
        cid = uuid.UUID(row["id"])
        if db.query(Company).filter(Company.id == cid).first() is None:
            db.add(
                Company(
                    id=cid,
                    name=row["name"],
                    domain=row.get("domain"),
                    careers_url=row.get("careers_url"),
                    ats_type=row.get("ats_type"),
                    ats_slug=row.get("ats_slug"),
                    status=row.get("status", "pending"),
                    added_by=row.get("added_by", "admin"),
                    tags=row.get("tags") or [],
                )
            )
            counts["companies"] += 1
    db.flush()

    for row in payload.get("jobs") or []:
        jid = uuid.UUID(row["id"])
        if db.query(Job).filter(Job.id == jid).first() is None:
            db.add(
                Job(
                    id=jid,
                    dedupe_key=row["dedupe_key"],
                    canonical_url=row["canonical_url"],
                    apply_url=row.get("apply_url"),
                    title=row["title"],
                    company=row["company"],
                    company_id=uuid.UUID(row["company_id"]) if row.get("company_id") else None,
                    location=row.get("location"),
                    remote_flag=row.get("remote_flag"),
                    job_type=row.get("job_type"),
                    description=row.get("description"),
                    posted_at=_parse_dt(row.get("posted_at")),
                    source_key=row["source_key"],
                    sources=row.get("sources") or [],
                )
            )
            counts["jobs"] += 1
    db.flush()

    for row in payload.get("user_job_matches") or []:
        mid = uuid.UUID(row["id"])
        if db.query(UserJobMatch).filter(UserJobMatch.id == mid).first() is None:
            db.add(
                UserJobMatch(
                    id=mid,
                    user_id=uuid.UUID(row["user_id"]),
                    job_id=uuid.UUID(row["job_id"]),
                    quick_score=float(row.get("quick_score") or 0.0),
                    ai_score=row.get("ai_score"),
                    ai_reasoning=row.get("ai_reasoning"),
                    key_matches=row.get("key_matches") or [],
                    status=row.get("status", "new"),
                    created_at=_parse_dt(row.get("created_at")),
                )
            )
            counts["matches"] += 1

    db.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Export v3 multi-user database backup JSON.")
    parser.add_argument("--output", default="backup_export.json", help="Output JSON file path")
    args = parser.parse_args()

    from db.database import SessionLocal

    db = SessionLocal()
    try:
        data = export_backup_json(db)
        Path(args.output).write_text(json.dumps(data, indent=2), encoding="utf-8")
    finally:
        db.close()


if __name__ == "__main__":
    main()
