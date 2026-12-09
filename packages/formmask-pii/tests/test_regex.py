"""Scaffold tests: regex PII candidates and generator mapping."""

from __future__ import annotations

from formmask_pii import RegexDetector, generator_for_pii_type


def test_regex_detector_finds_common_types() -> None:
    text = (
        "Email alice@example.com, SSN 123-45-6789, "
        "phone (555) 123-4567, account 1234 5678 9012, "
        "date 03/15/1985"
    )
    candidates = RegexDetector().detect(text, page=2, page_type="summary")
    types = {candidate.pii_type for candidate in candidates}

    assert {"email", "ssn", "phone", "account", "date"} <= types
    assert all(candidate.page == 2 for candidate in candidates)
    assert all(candidate.page_type == "summary" for candidate in candidates)


def test_regex_detector_skips_overlapping_matches() -> None:
    candidates = RegexDetector().detect("Call (555) 123-4567", page=1)
    assert [candidate.pii_type for candidate in candidates] == ["phone"]


def test_generator_mapping_is_a_copy() -> None:
    generator = generator_for_pii_type("email")
    assert generator == {"type": "email"}

    generator["type"] = "blank"
    assert generator_for_pii_type("email") == {"type": "email"}
    assert generator_for_pii_type("unknown") == {"type": "blank"}
