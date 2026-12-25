"""
scripts/import_companies.py
---------------------------
Phase 4 CSV company seed-list importer (§7.2).
Accepts CSV with columns `name, careers_url, region, industry`, deduplicates
against existing `companies` rows, and optionally runs ATS auto-detection.
"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from db.models import Company
from sources.detector import detect_company_ats, extract_domain
from sources.http_client import PoliteHttpClient


_SHARED_ATS_HOSTS = {
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.ashbyhq.com",
    "jobs.smartrecruiters.com",
    "careers.smartrecruiters.com",
    "apply.workable.com",
}


def import_companies_csv(
    db: Session,
    csv_text: str,
    *,
    run_detection: bool = False,
    http_client: Optional[PoliteHttpClient] = None,
) -> Dict[str, int]:
    """Import companies from CSV text and return summary counts."""
    reader = csv.DictReader(io.StringIO((csv_text or "").strip()))
    stats = {"imported": 0, "skipped_duplicate": 0, "verified": 0, "unsupported": 0}

    for raw_row in reader:
        row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in raw_row.items()}
        name = row.get("name") or ""
        careers_url = row.get("careers_url") or ""
        if not name:
            continue

        domain = extract_domain(careers_url) if careers_url else None
        existing = None
        if domain and domain not in _SHARED_ATS_HOSTS:
            existing = db.query(Company).filter(Company.domain == domain).first()
        if existing is None and careers_url:
            existing = db.query(Company).filter(Company.careers_url == careers_url).first()
        if existing is None:
            existing = db.query(Company).filter(Company.name.ilike(name)).first()
        if existing is not None:
            stats["skipped_duplicate"] += 1
            continue

        tags: List[str] = [t for t in (row.get("region"), row.get("industry")) if t]
        ats_type: Optional[str] = None
        ats_slug: Optional[str] = None
        status = "pending"
        last_job_count = 0

        if run_detection and careers_url:
            det = detect_company_ats(careers_url, company_name=name, http_client=http_client)
            ats_type = det.ats_type
            ats_slug = det.ats_slug
            status = det.status
            last_job_count = det.job_count
            if status == "verified":
                stats["verified"] += 1
            else:
                stats["unsupported"] += 1

        comp = Company(
            id=uuid.uuid4(),
            name=name[:255],
            domain=(domain[:255] if domain else None),
            careers_url=(careers_url[:1000] if careers_url else None),
            ats_type=ats_type,
            ats_slug=ats_slug,
            status=status,
            added_by="admin",
            tags=tags,
            last_job_count=last_job_count,
        )
        db.add(comp)
        db.flush()
        stats["imported"] += 1

    db.commit()
    return stats
