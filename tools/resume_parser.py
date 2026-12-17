"""
tools/resume_parser.py
----------------------
Hardened, domain-agnostic resume PDF parser for multi-user onboarding.

Features:
    - Strict PDF validation: <= 5 MB, %PDF- magic bytes, <= 10 pages, <= 10s parse timeout.
    - PII stripping (`strip_pii`): removes emails, phones, URLs, and street/postal
      addresses before any LLM call or digest generation.
    - SHA-256 `resume_hash` for change detection and embedding recomputation.
    - Multi-field skill & experience extraction (engineering, AI/data, design,
      product, marketing, finance, operations).
    - Compact `profile_digest` (~350 tokens) for prompt-cache-friendly LLM review.
"""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Dict, List

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PDF_PAGES = 10
PDF_PARSE_TIMEOUT_SECS = 10.0

# Domain-agnostic skill vocabulary across tech, design, product, marketing, finance
_GENERAL_SKILLS = [
    # Software & Data
    "Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Rust", "Ruby", "PHP", "SQL",
    "React", "Next.js", "Vue", "Angular", "Node.js", "FastAPI", "Django", "Flask", "Spring Boot",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "Docker", "Kubernetes", "AWS", "GCP", "Azure",
    "Git", "Linux", "GraphQL", "REST API", "PyTorch", "TensorFlow", "Scikit-learn", "Pandas",
    "NumPy", "LangChain", "LLM", "NLP", "Computer Vision", "Machine Learning", "Deep Learning",
    "Tableau", "Power BI", "Spark", "Airflow",
    # Design & Creative
    "Figma", "Adobe XD", "Sketch", "Photoshop", "Illustrator", "InDesign", "After Effects",
    "UI/UX", "Wireframing", "Prototyping", "User Research", "Design Systems", "Blender",
    # Product & Operations
    "Product Management", "Agile", "Scrum", "JIRA", "Notion", "Roadmapping", "A/B Testing",
    "PRDs", "Market Research", "Operations", "Supply Chain",
    # Marketing & Growth
    "SEO", "SEM", "Google Analytics", "Meta Ads", "Google Ads", "Content Marketing",
    "Copywriting", "Social Media", "HubSpot", "Email Marketing", "CRM", "Salesforce",
    # Finance & Business
    "Excel", "Financial Modeling", "Valuation", "DCF", "Accounting", "Tally", "Bloomberg",
    "Financial Analysis", "Budgeting", "Auditing", "Corporate Finance", "Investment Banking",
]


def validate_pdf_bytes(data: bytes) -> None:
    """Validate PDF size, magic bytes, structure, and page count."""
    if not data or not isinstance(data, (bytes, bytearray)):
        raise ValueError("Uploaded file is empty")
    if len(data) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds maximum allowed size of {MAX_PDF_BYTES // (1024 * 1024)} MB")
    if not bytes(data).lstrip().startswith(b"%PDF-"):
        raise ValueError("Invalid file format: missing %PDF- header")
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) is required to parse PDFs")
    try:
        with fitz.open(stream=bytes(data), filetype="pdf") as doc:
            if doc.page_count < 1:
                raise ValueError("PDF contains zero pages")
            if doc.page_count > MAX_PDF_PAGES:
                raise ValueError(f"PDF exceeds maximum allowed {MAX_PDF_PAGES} pages (got {doc.page_count})")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Corrupt or unreadable PDF: {exc}") from exc


def _extract_fitz_text(data: bytes) -> str:
    with fitz.open(stream=data, filetype="pdf") as doc:
        chunks: List[str] = []
        for page in doc:
            blocks = page.get_text("blocks", sort=True)
            for block in blocks:
                if len(block) >= 7 and block[6] != 0:
                    continue
                if len(block) >= 5:
                    text = str(block[4]).strip()
                    if text:
                        chunks.append(text)
        return "\n".join(chunks).strip()


def extract_text_from_pdf_bytes(
    data: bytes,
    timeout_secs: float = PDF_PARSE_TIMEOUT_SECS,
) -> str:
    """Validate and extract spatial-ordered text from PDF bytes with a hard timeout."""
    validate_pdf_bytes(data)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_extract_fitz_text, bytes(data))
        try:
            text = future.result(timeout=timeout_secs)
        except FuturesTimeoutError as exc:
            raise TimeoutError(f"PDF parsing exceeded {timeout_secs}s timeout") from exc

    if not text:
        raise ValueError("Could not extract any readable text from PDF")
    return text


def extract_text_from_pdf(file_path: str) -> str:
    """Read a PDF file from disk and extract text using the hardened parser."""
    with open(file_path, "rb") as fh:
        return extract_text_from_pdf_bytes(fh.read())


def compute_resume_hash(text: str) -> str:
    """Return SHA-256 hex digest of normalized resume text."""
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def strip_pii(text: str) -> str:
    """Redact emails, phone numbers, URLs, and street/postal addresses before LLM calls."""
    if not text:
        return ""
    cleaned = text
    # Emails
    cleaned = re.sub(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", "[EMAIL]", cleaned)
    # URLs & social handles
    cleaned = re.sub(r"https?://\S+|www\.\S+", "[URL]", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:linkedin\.com|github\.com|behance\.net|dribbble\.com)/\S+", "[URL]", cleaned, flags=re.IGNORECASE)
    # Phone numbers (international & local)
    cleaned = re.sub(r"(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{2,4}\)?[\s\-]?)\d{3,5}[\s\-]?\d{4,6}", "[PHONE]", cleaned)
    # Explicit address labels & postal codes
    cleaned = re.sub(r"(?im)^(?:address|residence|location)\s*[:\-].*$", "[ADDRESS]", cleaned)
    cleaned = re.sub(r"\b\d{5,6}\b", "[POSTAL]", cleaned)
    return cleaned.strip()


def extract_skills_general(text: str) -> List[str]:
    """Extract matching skills across technical and non-technical domains."""
    if not text:
        return []
    found: List[str] = []
    lower = text.lower()
    for skill in _GENERAL_SKILLS:
        pattern = r"(?<![a-z0-9])" + re.escape(skill.lower()) + r"(?![a-z0-9])"
        if re.search(pattern, lower):
            found.append(skill)
    return found


def _extract_section_items(text: str) -> Dict[str, List[str]]:
    """Split resume text into education and experience bullet lines."""
    sections: Dict[str, List[str]] = {"education": [], "experience": []}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower().strip(":- ")
        if re.match(r"^(education|academic|qualifications?)$", low):
            current = "education"
            continue
        if re.match(r"^(experience|work\s+history|employment|internships?)$", low):
            current = "experience"
            continue
        if re.match(r"^(skills|projects|certifications|achievements|awards|summary)$", low):
            current = None
            continue
        if current and len(line) > 3:
            sections[current].append(line[:240])
    return sections


def infer_experience_level(text: str, experience: List[Dict[str, Any]]) -> str:
    """Infer candidate seniority ('intern' | 'entry' | 'mid' | 'senior')."""
    lower = (text or "").lower()
    yr_matches = [int(y) for y in re.findall(r"\b(\d{1,2})\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience\b", lower)]
    max_yrs = max(yr_matches) if yr_matches else 0
    if max_yrs >= 5:
        return "senior"
    if max_yrs >= 2:
        return "mid"
    if any(k in lower for k in ("b.tech", "b.e.", "b.sc", "b.a.", "mba", "undergraduate", "student", "expected 202", "intern")):
        return "intern"
    if experience:
        return "entry"
    return "intern"


def build_profile_digest(
    headline: str,
    skills: List[str],
    education: List[Dict[str, Any]],
    experience: List[Dict[str, Any]],
    experience_level: str,
    redacted_text: str,
) -> str:
    """Build a compact (~350 tokens / <=1400 chars) PII-free profile digest for LLM matching."""
    edu_str = "; ".join(str(e.get("summary") or e) for e in education[:2])
    exp_str = "; ".join(str(e.get("summary") or e) for e in experience[:3])
    skills_str = ", ".join(skills[:25])

    parts = [
        f"Level: {experience_level}",
        f"Headline: {headline}" if headline else "",
        f"Skills: {skills_str}" if skills_str else "",
        f"Education: {edu_str}" if edu_str else "",
        f"Experience: {exp_str}" if exp_str else "",
    ]
    digest = "\n".join(p for p in parts if p).strip()
    if len(digest) < 250 and redacted_text:
        remaining = 1400 - len(digest) - 20
        if remaining > 80:
            snippet = re.sub(r"\s+", " ", redacted_text)[:remaining]
            digest = f"{digest}\nSummary: {snippet}".strip()
    return digest[:1400]


def parse_resume_bytes(data: bytes) -> Dict[str, Any]:
    """Parse uploaded PDF bytes into structured, PII-safe profile fields."""
    raw_text = extract_text_from_pdf_bytes(data)
    redacted = strip_pii(raw_text)
    resume_hash = compute_resume_hash(raw_text)

    skills = extract_skills_general(redacted)
    sections = _extract_section_items(redacted)
    education = [{"summary": item} for item in sections["education"][:5]]
    experience = [{"summary": item} for item in sections["experience"][:8]]
    experience_level = infer_experience_level(redacted, experience)

    # Derive a concise headline without PII
    non_empty_lines = [ln.strip() for ln in redacted.splitlines() if ln.strip() and "[" not in ln[:12]]
    headline = (non_empty_lines[0][:120] if non_empty_lines else "Candidate")

    profile_digest = build_profile_digest(
        headline=headline,
        skills=skills,
        education=education,
        experience=experience,
        experience_level=experience_level,
        redacted_text=redacted,
    )

    return {
        "resume_text": raw_text,
        "resume_hash": resume_hash,
        "headline": headline,
        "skills": skills,
        "education": education,
        "experience": experience,
        "experience_level": experience_level,
        "profile_digest": profile_digest,
    }
