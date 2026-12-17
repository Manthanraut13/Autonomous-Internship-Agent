"""
pipeline/job_extractor.py
-------------------------
Extracts structured `job_facts` (`required_skills`, `seniority`, `domain`,
`summary`) using deterministic rules first, falling back to shared Groq ONLY
when rules are inconclusive.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from tools.resume_parser import extract_skills_general

_DOMAIN_RULES = [
    ("ai_data", ("machine learning", "deep learning", "llm", "genai", "nlp", "data science", "pytorch", "tensorflow", "langchain")),
    ("design", ("figma", "ui/ux", "ux", "product design", "graphic design", "wirefram", "prototyp")),
    ("product", ("product manager", "product management", "roadmap", "scrum", "prd", "a/b test")),
    ("marketing", ("marketing", "seo", "sem", "social media", "copywriting", "growth", "hubspot", "google ads")),
    ("finance", ("finance", "accounting", "valuation", "dcf", "financial modeling", "audit", "investment banking")),
    ("software", ("software", "backend", "frontend", "full stack", "fullstack", "devops", "python", "react", "java", "golang")),
]


def infer_seniority(title: str, description: str = "") -> str:
    """Infer job seniority ('intern' | 'entry' | 'mid' | 'senior')."""
    t = (title or "").lower()
    if any(k in t for k in ("intern", "internship", "co-op", "coop", "trainee", "apprentice")):
        return "intern"
    if any(k in t for k in ("senior", "sr.", "lead", "staff", "principal", "director", "vp")):
        return "senior"
    if any(k in t for k in ("junior", "jr.", "entry", "associate", "graduate", "new grad")):
        return "entry"
    d = (description or "")[:1200].lower()
    yrs = [int(y) for y in re.findall(r"\b(\d{1,2})\+?\s*(?:years?|yrs?)\b", d)]
    if yrs and max(yrs) >= 5:
        return "senior"
    if yrs and max(yrs) >= 2:
        return "mid"
    return "entry"


def infer_domain(title: str, description: str = "") -> str:
    """Infer primary job domain across tech and non-tech fields."""
    text = f"{title or ''} {(description or '')[:1200]}".lower()
    for domain, keywords in _DOMAIN_RULES:
        if any(kw in text for kw in keywords):
            return domain
    return "general"


def summarize_jd(description: str, max_chars: int = 400) -> str:
    """Create a concise plain-text summary from the opening sentences of a JD."""
    cleaned = re.sub(r"\s+", " ", (description or "").strip())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rsplit(" ", 1)[0] + "..."


def extract_job_facts_rules(title: str, description: str = "") -> Dict[str, Any]:
    """Rule-based extraction of skills, seniority, domain, and summary (0 LLM tokens)."""
    combined = f"{title or ''}\n{description or ''}"
    skills: List[str] = extract_skills_general(combined)
    return {
        "required_skills": skills,
        "seniority": infer_seniority(title, description),
        "domain": infer_domain(title, description),
        "summary": summarize_jd(description),
        "extracted_by": "rules",
    }
