"""Tests for per-user location & remote_mode hard filtering in v3 `quick_matcher`."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.models import Job, JobFact, UserPreference, UserProfile
from pipeline.quick_matcher import passes_hard_filters


def _job(location="San Francisco, CA", remote_flag=False):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return Job(
        id=uuid.uuid4(),
        dedupe_key=str(uuid.uuid4()),
        canonical_url="https://example.com/1",
        title="Software Intern",
        company="Acme",
        location=location,
        remote_flag=remote_flag,
        job_type="internship",
        first_seen_at=now,
        last_seen_at=now,
        source_key="remotive",
    )


def _pref(locations=None, remote_mode="any"):
    return UserPreference(
        user_id=uuid.uuid4(),
        locations=locations or [],
        remote_mode=remote_mode,
        max_age_days=7,
    )


def test_location_and_remote_filters_per_user():
    fact = JobFact(seniority="intern", required_skills=[], domain="software")
    prof = UserProfile(experience_level="intern", skills=[])

    assert passes_hard_filters(_job("Bengaluru, India"), fact, _pref(["India"]), prof)
    assert not passes_hard_filters(_job("New York, USA"), fact, _pref(["India"]), prof)
    assert passes_hard_filters(_job("Remote", remote_flag=True), fact, _pref(["India"], remote_mode="any"), prof)
    assert not passes_hard_filters(_job("Remote", remote_flag=True), fact, _pref(["India"], remote_mode="onsite"), prof)
    assert not passes_hard_filters(_job("London, UK", remote_flag=False), fact, _pref([], remote_mode="remote"), prof)
