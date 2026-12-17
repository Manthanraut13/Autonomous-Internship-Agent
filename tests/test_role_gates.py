"""Tests for role/seniority gates, prompt-prefix ordering, and jd_matcher token accounting."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.prompts import MATCH_SYSTEM_PROMPT
from db.models import Job, JobFact, UserPreference, UserProfile
from pipeline.job_extractor import infer_seniority
from pipeline.quick_matcher import passes_hard_filters
from tools.jd_matcher import build_match_messages


def test_seniority_gate_blocks_senior_for_intern_user():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    senior_job = Job(
        id=uuid.uuid4(),
        dedupe_key="s1",
        canonical_url="https://example.com/s1",
        title="Senior Backend Engineer",
        company="Acme",
        job_type="full-time",
        first_seen_at=now,
        last_seen_at=now,
        source_key="remotive",
    )
    fact = JobFact(seniority=infer_seniority(senior_job.title), required_skills=[], domain="software")
    pref = UserPreference(user_id=uuid.uuid4(), job_types=["internship", "full-time"], max_age_days=7)
    prof = UserProfile(experience_level="intern", skills=[])

    assert fact.seniority == "senior"
    assert not passes_hard_filters(senior_job, fact, pref, prof)


def test_prompt_prefix_order_and_level_cap_rubric():
    assert "strictly below 45" in MATCH_SYSTEM_PROMPT
    msgs = build_match_messages(
        profile_digest="Level: intern\nSkills: Python, SQL",
        job_description="We are hiring a Data Science Intern.",
        job_facts_text="Skills: Python, SQL; Seniority: intern",
    )
    assert msgs[0][0] == "system"
    assert msgs[1][0] == "human"
    assert msgs[1][1].index("Candidate Profile") < msgs[1][1].index("Target Job Description")
