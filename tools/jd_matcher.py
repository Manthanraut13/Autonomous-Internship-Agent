"""
tools/jd_matcher.py
-------------------
Matches a redacted candidate profile against a job description using a Groq LLM.
Places static system prompt + profile digest at the prefix for prompt caching,
accepts an explicit `api_key` (shared or decrypted BYO), and returns token counts.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from config.prompts import MATCH_SYSTEM_PROMPT
from config.settings import settings

logger = logging.getLogger(__name__)

MIN_LLM_DESCRIPTION_CHARS = 400


class MatchResult(BaseModel):
    """Pydantic model for the structured JSON output from the LLM."""

    score: int = Field(
        description="An integer from 0 to 100 representing how accurately the candidate matches the job."
    )
    reasoning: str = Field(
        description="A concise, 2-3 sentence honest explanation of why this specific score was awarded."
    )
    key_matches: List[str] = Field(
        description="List of specific skills, tools, or projects from the profile that directly match the role."
    )
    gaps: List[str] = Field(
        description="List of missing technologies, domain requirements, or qualifications from the job description."
    )


def build_match_messages(
    profile_digest: str,
    job_description: str,
    job_facts_text: str = "",
    format_instructions: str = "",
) -> List[Tuple[str, str]]:
    """Order prompt prefix as: static rubric -> profile_digest -> dynamic job context."""
    system_msg = MATCH_SYSTEM_PROMPT
    if format_instructions:
        system_msg = f"{system_msg}\n\n{format_instructions}"

    human_msg = (
        f"### Candidate Profile:\n{profile_digest[:2000]}\n\n"
        + (f"### Extracted Job Facts:\n{job_facts_text[:600]}\n\n" if job_facts_text else "")
        + f"### Target Job Description:\n{job_description[:3000]}"
    )
    return [("system", system_msg), ("human", human_msg)]


def match_resume_to_job(
    resume_text: str,
    job_description: str,
    max_retries: int = 3,
    api_key: Optional[str] = None,
    job_facts_text: str = "",
    models: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Evaluate candidate-to-job fit via Groq, returning score, reasoning, and token usage."""
    if not job_description or len(job_description.strip()) < MIN_LLM_DESCRIPTION_CHARS:
        return {
            "score": None,
            "reasoning": (
                "Unscored — no real job description available for this listing "
                f"(text is {len((job_description or '').strip())} chars, "
                f"{MIN_LLM_DESCRIPTION_CHARS} required). "
                "Apply link only; no fit evaluation was performed."
            ),
            "key_matches": [],
            "gaps": [],
            "model": None,
            "tokens_in": 0,
            "tokens_out": 0,
        }

    resolved_key = api_key or settings.groq_api_key
    if not resolved_key:
        logger.warning("GROQ_API_KEY is not configured; returning unscored listing.")
        return {
            "score": None,
            "reasoning": "Unscored — GROQ_API_KEY is not configured; apply link only.",
            "key_matches": [],
            "gaps": [],
            "model": None,
            "tokens_in": 0,
            "tokens_out": 0,
        }

    candidate_models = list(models) if models else [
        settings.groq_model,
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.6-27b",
    ]
    models_to_try: List[str] = []
    for m in candidate_models:
        if m and m not in models_to_try:
            models_to_try.append(m)

    parser = JsonOutputParser(pydantic_object=MatchResult)
    fmt_instructions = parser.get_format_instructions()
    messages = build_match_messages(
        profile_digest=resume_text,
        job_description=job_description,
        job_facts_text=job_facts_text,
        format_instructions=fmt_instructions,
    )
    lc_messages = [SystemMessage(content=messages[0][1]), HumanMessage(content=messages[1][1])]

    for model_name in models_to_try:
        try:
            llm = ChatGroq(
                api_key=resolved_key,
                model=model_name,
                temperature=0.15,
            )
            for attempt in range(1, max_retries + 1):
                try:
                    raw_msg = llm.invoke(lc_messages)
                    parsed = parser.invoke(raw_msg)
                    usage = getattr(raw_msg, "usage_metadata", None) or {}
                    tokens_in = int(usage.get("input_tokens") or 0)
                    tokens_out = int(usage.get("output_tokens") or 0)
                    if "score" in parsed and parsed["score"] is not None:
                        parsed["score"] = max(0, min(100, int(parsed["score"])))
                    parsed.setdefault("key_matches", [])
                    parsed.setdefault("gaps", [])
                    parsed["model"] = model_name
                    parsed["tokens_in"] = tokens_in
                    parsed["tokens_out"] = tokens_out
                    return parsed
                except Exception as exc:
                    err_str = str(exc)
                    if "404" in err_str or "decommissioned" in err_str or "model_not_found" in err_str:
                        logger.warning("Groq model %s unavailable (%s), trying next...", model_name, exc)
                        break
                    if "429" in err_str or "rate_limit" in err_str.lower():
                        time.sleep(4 * attempt)
                    else:
                        logger.warning("Error evaluating on %s (attempt %d/%d): %s", model_name, attempt, max_retries, exc)
                        time.sleep(2)
        except Exception as outer_exc:
            logger.warning("Failed to initialize model %s: %s", model_name, outer_exc)
            continue

    return {
        "score": None,
        "reasoning": "AI evaluation temporarily unavailable across configured models; apply link preserved.",
        "key_matches": [],
        "gaps": [],
        "model": None,
        "tokens_in": 0,
        "tokens_out": 0,
    }
