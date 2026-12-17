"""
pipeline/enrich.py
------------------
Stage 2 (`ENRICH`): queries ONLY `jobs` missing `job_facts`, extracts structured
metadata + 384-dim embeddings in batch, and computes missing `user_profiles.profile_embedding`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Dict

from sqlalchemy.orm import Session

from db.models import Job, JobFact, UserProfile
from pipeline.job_extractor import extract_job_facts_rules
from pipeline.run_manager import log_event
from tools.semantic_matcher import compute_embeddings


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def run_enrich(db: Session, run_id: uuid.UUID, batch_size: int = 100) -> Dict[str, int]:
    """Enrich un-extracted jobs and un-embedded user profiles."""
    existing_fact_ids = db.query(JobFact.job_id)
    pending_jobs = (
        db.query(Job)
        .filter(~Job.id.in_(existing_fact_ids))
        .order_by(Job.last_seen_at.desc())
        .all()
    )

    jobs_enriched = 0
    for start in range(0, len(pending_jobs), batch_size):
        chunk = pending_jobs[start : start + batch_size]
        texts = [f"{j.title}\n{(j.description or '')[:1500]}" for j in chunk]
        embeddings = compute_embeddings(texts)

        for job, emb in zip(chunk, embeddings):
            facts = extract_job_facts_rules(job.title, job.description or "")
            db.add(
                JobFact(
                    job_id=job.id,
                    required_skills=facts["required_skills"],
                    seniority=facts["seniority"],
                    domain=facts["domain"],
                    summary=facts["summary"],
                    embedding=emb,
                    extracted_by=facts["extracted_by"],
                    created_at=_utcnow(),
                )
            )
            jobs_enriched += 1
        db.commit()

    # Compute missing user profile embeddings
    profiles_to_embed = (
        db.query(UserProfile)
        .filter(UserProfile.profile_embedding.is_(None))
        .all()
    )
    profiles_enriched = 0
    if profiles_to_embed:
        profile_texts = [
            (p.profile_digest or p.resume_text or p.headline or "")[:1500]
            for p in profiles_to_embed
        ]
        valid_pairs = [(p, t) for p, t in zip(profiles_to_embed, profile_texts) if t.strip()]
        if valid_pairs:
            p_embs = compute_embeddings([t for _, t in valid_pairs])
            for (profile, _), emb in zip(valid_pairs, p_embs):
                profile.profile_embedding = emb
                profiles_enriched += 1
            db.commit()

    log_event(
        db,
        run_id,
        "INFO",
        "enrich",
        f"jobs_enriched={jobs_enriched} profiles_enriched={profiles_enriched}",
    )
    return {"jobs_enriched": jobs_enriched, "profiles_enriched": profiles_enriched}
