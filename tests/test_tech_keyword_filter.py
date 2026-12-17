"""Tests for hardened resume_parser (PDF security, PII stripping, multi-field skills) and run_pipeline CLI."""

from __future__ import annotations

import os
import sys

import fitz
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.job_extractor import extract_job_facts_rules
from tools.resume_parser import (
    MAX_PDF_BYTES,
    compute_resume_hash,
    parse_resume_bytes,
    strip_pii,
    validate_pdf_bytes,
)


def _make_pdf_bytes(text: str, pages: int = 1) -> bytes:
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), text)
    return doc.tobytes()


def test_pdf_validation_rejects_spoofed_oversized_and_too_many_pages():
    with pytest.raises(ValueError, match="%PDF-"):
        validate_pdf_bytes(b"NOT_A_PDF_HEADER")

    with pytest.raises(ValueError, match="maximum allowed size"):
        validate_pdf_bytes(b"%PDF-1.4" + b"0" * MAX_PDF_BYTES)

    too_many = _make_pdf_bytes("Page", pages=11)
    with pytest.raises(ValueError, match="maximum allowed 10 pages"):
        validate_pdf_bytes(too_many)


def test_strip_pii_and_multi_field_resume_parsing():
    raw = (
        "Jane Doe\n"
        "jane.doe@example.com | +1 415 555 0199 | https://linkedin.com/in/janedoe\n"
        "Address: 123 Market St, San Francisco 94105\n"
        "Skills: Figma, UI/UX, Wireframing, Prototyping, User Research\n"
        "Education: B.Des Interaction Design (Expected 2026)\n"
    )
    pdf_bytes = _make_pdf_bytes(raw)
    parsed = parse_resume_bytes(pdf_bytes)

    assert "Figma" in parsed["skills"]
    assert "UI/UX" in parsed["skills"]
    assert parsed["experience_level"] == "intern"
    assert len(parsed["resume_hash"]) == 64
    assert compute_resume_hash(parsed["resume_text"]) == parsed["resume_hash"]

    # PII must not appear in profile_digest
    digest = parsed["profile_digest"]
    assert "jane.doe@example.com" not in digest
    assert "555 0199" not in digest
    assert "linkedin.com/in/janedoe" not in digest
    assert "123 Market St" not in digest

    # Direct strip_pii check
    redacted = strip_pii(raw)
    assert "[EMAIL]" in redacted
    assert "[PHONE]" in redacted
    assert "[URL]" in redacted
    assert "[ADDRESS]" in redacted


def test_job_extractor_supports_non_tech_domains():
    facts = extract_job_facts_rules(
        "Finance & Valuation Intern",
        "Assist with DCF, Financial Modeling, Excel, and Accounting analysis.",
    )
    assert facts["seniority"] == "intern"
    assert facts["domain"] == "finance"
    assert "Excel" in facts["required_skills"]
    assert "DCF" in facts["required_skills"]
