"""
routers/profile.py
------------------
User onboarding progress, profile management, secure PDF resume upload/parsing
with PII stripping and optional Groq REST structuring fallback, and onboarding completion.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth.dependencies import require_active_user
from config.settings import settings
from db.database import get_db
from db.models import AuditLog, LlmUsage, User, UserPreference, UserProfile
from tools import resume_parser
from tools.auth_guard import SlidingWindowRateLimiter
from tools.resume_parser import (
    MAX_PDF_BYTES,
    _extract_section_items,
    build_profile_digest,
    compute_resume_hash,
    extract_skills_general,
    infer_experience_level,
    strip_pii,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["profile"])

# Rate limit resume uploads: 5 attempts per 15 minutes per user
_resume_limiter = SlidingWindowRateLimiter(max_failures=5, window_secs=900.0)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
VALID_EXPERIENCE_LEVELS = {"intern", "entry", "mid", "senior"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ist_today():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).date()


def _serialize_profile(user_id: uuid.UUID, profile: Optional[UserProfile]) -> Dict[str, Any]:
    """Serialize UserProfile (never exposing raw resume_text or profile_embedding)."""
    if profile is None:
        return {
            "user_id": str(user_id),
            "headline": None,
            "skills": [],
            "education": [],
            "experience": [],
            "experience_level": "intern",
            "resume_hash": None,
            "has_resume": False,
            "profile_digest": None,
            "updated_at": None,
        }
    return {
        "user_id": str(profile.user_id),
        "headline": profile.headline,
        "skills": list(profile.skills or []),
        "education": list(profile.education or []),
        "experience": list(profile.experience or []),
        "experience_level": profile.experience_level or "intern",
        "resume_hash": profile.resume_hash,
        "has_resume": bool(profile.resume_hash or profile.resume_text),
        "profile_digest": profile.profile_digest,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


def _clean_skills(raw_skills: List[Any]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for item in raw_skills:
        if not isinstance(item, str):
            continue
        s = item.strip()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s[:80])
    return cleaned[:50]


def _normalize_entries(raw_items: Any, limit: int) -> Optional[List[Dict[str, Any]]]:
    if not isinstance(raw_items, list):
        return None
    out: List[Dict[str, Any]] = []
    for item in raw_items[:limit]:
        if isinstance(item, dict):
            out.append(item)
        elif isinstance(item, str) and item.strip():
            out.append({"summary": item.strip()[:240]})
    return out


class OnboardingStepRequest(BaseModel):
    onboarding_step: int = Field(..., ge=0, le=8)


class ProfileUpdateRequest(BaseModel):
    headline: Optional[str] = Field(default=None, max_length=255)
    skills: Optional[List[str]] = None
    education: Optional[List[Dict[str, Any]]] = None
    experience: Optional[List[Dict[str, Any]]] = None
    experience_level: Optional[Literal["intern", "entry", "mid", "senior"]] = None


class OnboardingCompleteRequest(BaseModel):
    accept_privacy: Optional[bool] = True


@router.patch("/me/onboarding-step")
def update_onboarding_step(
    payload: OnboardingStepRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Persist onboarding wizard step (0..8) for the active user."""
    user.onboarding_step = payload.onboarding_step
    db.commit()
    db.refresh(user)
    return {"onboarding_step": user.onboarding_step}


@router.get("/profile")
def get_profile(
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Fetch the current user's profile, or safe defaults if not yet created."""
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    return _serialize_profile(user.id, profile)


@router.put("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Upsert manual/reviewed profile fields, rebuild digest, and reset embedding on change."""
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    is_new = profile is None
    if profile is None:
        profile = UserProfile(
            user_id=user.id,
            skills=[],
            education=[],
            experience=[],
            experience_level="intern",
        )
        db.add(profile)

    before_state = (
        profile.headline,
        list(profile.skills or []),
        list(profile.education or []),
        list(profile.experience or []),
        profile.experience_level,
    )

    fields_set = payload.model_fields_set
    if "headline" in fields_set:
        profile.headline = payload.headline.strip()[:255] if (payload.headline and payload.headline.strip()) else None
    if "skills" in fields_set and payload.skills is not None:
        profile.skills = _clean_skills(payload.skills)
    if "education" in fields_set and payload.education is not None:
        profile.education = list(payload.education)
    if "experience" in fields_set and payload.experience is not None:
        profile.experience = list(payload.experience)
    if "experience_level" in fields_set and payload.experience_level is not None:
        profile.experience_level = payload.experience_level

    after_state = (
        profile.headline,
        list(profile.skills or []),
        list(profile.education or []),
        list(profile.experience or []),
        profile.experience_level,
    )
    changed = is_new or (before_state != after_state)

    profile.profile_digest = build_profile_digest(
        headline=profile.headline or "",
        skills=list(profile.skills or []),
        education=list(profile.education or []),
        experience=list(profile.experience or []),
        experience_level=profile.experience_level or "intern",
        redacted_text=strip_pii(profile.resume_text or ""),
    )
    if changed:
        profile.profile_embedding = None
    profile.updated_at = _utcnow()

    db.commit()
    db.refresh(profile)
    return _serialize_profile(user.id, profile)


def _try_groq_structure(
    db: Session,
    user_id: uuid.UUID,
    redacted_text: str,
) -> Optional[Dict[str, Any]]:
    """Optionally run 1-call Groq REST structuring on PII-stripped text within 80% budget."""
    groq_key = (settings.groq_api_key or "").strip()
    if not groq_key:
        return None

    today_ist = _ist_today()
    used_today = int(
        db.query(func.coalesce(func.sum(LlmUsage.tokens_in + LlmUsage.tokens_out), 0))
        .filter(LlmUsage.date == today_ist, LlmUsage.key_source == "shared")
        .scalar()
        or 0
    )
    budget_cap = int(settings.groq_daily_token_limit * 0.80)
    if used_today >= budget_cap:
        logger.info("Shared Groq budget cap reached (%s/%s); using rule-only resume parser.", used_today, budget_cap)
        return None

    system_prompt = (
        "Extract structured resume fields from the PII-redacted text. "
        "Return valid JSON only with keys: "
        '"headline" (string, max 120 chars), '
        '"skills" (array of concise skill strings), '
        '"education" (array of {"summary": string}), '
        '"experience" (array of {"summary": string}), '
        '"experience_level" (one of "intern", "entry", "mid", "senior").'
    )
    try:
        resp = httpx.post(
            GROQ_CHAT_COMPLETIONS_URL,
            headers={
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.groq_model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": redacted_text[:4000]},
                ],
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            logger.warning("Groq resume structuring returned HTTP %s; falling back to rules.", resp.status_code)
            return None

        body = resp.json()
        usage = body.get("usage") or {}
        t_in = int(usage.get("prompt_tokens") or 0)
        t_out = int(usage.get("completion_tokens") or 0)
        model_name = str(body.get("model") or settings.groq_model)[:120]

        choices = body.get("choices") or []
        content = (choices[0].get("message") or {}).get("content") if choices else None
        if not isinstance(content, str) or not content.strip():
            return None

        raw_json = content.strip()
        if raw_json.startswith("```"):
            raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.IGNORECASE | re.DOTALL).strip()

        parsed = json.loads(raw_json)
        if not isinstance(parsed, dict):
            return None

        db.add(
            LlmUsage(
                id=uuid.uuid4(),
                user_id=user_id,
                date=today_ist,
                model=model_name,
                key_source="shared",
                calls=1,
                tokens_in=t_in,
                tokens_out=t_out,
            )
        )
        return parsed
    except Exception as exc:
        logger.warning("Groq resume structuring fallback (%s); using rule-only extraction.", type(exc).__name__)
        return None


@router.post("/profile/resume")
async def upload_resume(
    file: UploadFile = File(...),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Validate and parse uploaded PDF resume, strip PII, optionally refine via Groq REST."""
    if not _resume_limiter.record_attempt(str(user.id)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many resume uploads. Please wait before trying again.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF exceeds maximum allowed size of {MAX_PDF_BYTES // (1024 * 1024)} MB",
        )
    if not data.lstrip().startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format: missing %PDF- header",
        )

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        raw_text = resume_parser.extract_text_from_pdf(tmp_path)
    except TimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_408_REQUEST_TIMEOUT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    redacted = strip_pii(raw_text)
    resume_hash = compute_resume_hash(raw_text)

    # Rule-based baseline extraction on PII-stripped text
    skills = extract_skills_general(redacted)
    sections = _extract_section_items(redacted)
    education: List[Dict[str, Any]] = [{"summary": item} for item in sections["education"][:5]]
    experience: List[Dict[str, Any]] = [{"summary": item} for item in sections["experience"][:8]]
    experience_level = infer_experience_level(redacted, experience)
    non_empty_lines = [ln.strip() for ln in redacted.splitlines() if ln.strip() and "[" not in ln[:12]]
    headline: Optional[str] = non_empty_lines[0][:120] if non_empty_lines else "Candidate"

    # Optional 1-call Groq REST refinement (strictly PII-stripped input + 20% budget reserve)
    llm_structured = False
    llm_data = _try_groq_structure(db, user.id, redacted)
    if llm_data is not None:
        if isinstance(llm_data.get("headline"), str) and llm_data["headline"].strip():
            headline = strip_pii(llm_data["headline"].strip())[:255]
        if isinstance(llm_data.get("skills"), list):
            cleaned_llm_skills = _clean_skills(llm_data["skills"])
            if cleaned_llm_skills:
                skills = cleaned_llm_skills
        norm_edu = _normalize_entries(llm_data.get("education"), 5)
        if norm_edu is not None:
            education = norm_edu
        norm_exp = _normalize_entries(llm_data.get("experience"), 8)
        if norm_exp is not None:
            experience = norm_exp
        lvl = llm_data.get("experience_level")
        if isinstance(lvl, str) and lvl.strip().lower() in VALID_EXPERIENCE_LEVELS:
            experience_level = lvl.strip().lower()
        llm_structured = True

    profile_digest = build_profile_digest(
        headline=headline or "",
        skills=skills,
        education=education,
        experience=experience,
        experience_level=experience_level,
        redacted_text=redacted,
    )

    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    is_new = profile is None
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)

    changed = is_new or (profile.resume_hash != resume_hash) or (profile.profile_digest != profile_digest)

    profile.resume_text = raw_text
    profile.resume_hash = resume_hash
    profile.headline = headline
    profile.skills = skills
    profile.education = education
    profile.experience = experience
    profile.experience_level = experience_level
    profile.profile_digest = profile_digest
    if changed:
        profile.profile_embedding = None
    profile.updated_at = _utcnow()

    db.commit()
    db.refresh(profile)
    return {**_serialize_profile(user.id, profile), "llm_structured": llm_structured}


@router.post("/onboarding/complete")
def complete_onboarding(
    payload: Optional[OnboardingCompleteRequest] = Body(default=None),
    user: User = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    """Finalize onboarding, ensure profile/preference rows exist, and record privacy consent."""
    if payload is not None and payload.accept_privacy is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Privacy policy acceptance is required to complete onboarding.",
        )

    now = _utcnow()
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if profile is None:
        db.add(
            UserProfile(
                user_id=user.id,
                skills=[],
                education=[],
                experience=[],
                experience_level="intern",
                updated_at=now,
            )
        )

    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    if pref is None:
        db.add(
            UserPreference(
                user_id=user.id,
                job_types=[],
                target_roles=[],
                fields=[],
                include_keywords=[],
                exclude_keywords=[],
                exclude_companies=[],
                locations=[],
                remote_mode="any",
                min_stipend=None,
                max_age_days=7,
                min_quick_score=40.0,
                enabled_sources=[],
                watchlist_company_ids=[],
                muted_company_ids=[],
                digest_mode="both",
                updated_at=now,
            )
        )

    user.onboarding_step = 8
    user.privacy_accepted_at = now
    db.add(
        AuditLog(
            actor_id=user.id,
            action="onboarding.complete",
            target=str(user.id),
            meta={"onboarding_step": 8},
        )
    )
    db.commit()
    db.refresh(user)

    return {
        "status": user.status,
        "onboarding_step": user.onboarding_step,
        "privacy_accepted_at": user.privacy_accepted_at.isoformat(),
    }
