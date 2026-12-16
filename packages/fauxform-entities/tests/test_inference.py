"""Advisory entity grouping tests."""

from __future__ import annotations

from typing import Any

import pytest

from fauxform_entities import infer_entities


def _candidate(
    page: int,
    pii_type: str,
    text: str,
    label: str = "",
    *,
    page_type: str = "employee",
    y: float = 100.0,
    x: float = 10.0,
) -> dict[str, Any]:
    return {
        "page": page,
        "page_type": page_type,
        "pii_type": pii_type,
        "text": text,
        "label": label,
        "confidence": 0.85,
        "box_ref": [x, y, x + 80, y + 14],
        "box": [x, y, x + 80, y + 14],
    }


def _i9_candidates() -> list[dict[str, Any]]:
    candidates = [
        _candidate(1, "first_name", "Xavier", "First Name Given Name", y=171),
        _candidate(1, "last_name", "Blake", "Last Name (Family Name)", y=171, x=44),
        _candidate(1, "last_name", "Hart", "Employee Other Last Names Used", y=171, x=422),
        _candidate(1, "email", "xavier.blake@example.com", "E-mail Address", y=223),
        _candidate(1, "address", "4821 Cedar Ridge Road", "Address Street Number and Name", y=197),
        _candidate(1, "city", "Portland", "City or Town", y=197, x=307),
        _candidate(
            1,
            "person",
            "Xavier Blake",
            "Signature of Employee",
            y=357,
            x=44,
        ),
        _candidate(
            1,
            "person",
            "Quincy Hart, HR Manager",
            "Last Name First Name and Title of Employer or Authorized Representative",
            y=694,
            x=38,
        ),
        _candidate(
            1,
            "person",
            "Quincy Hart",
            "Signature of Employer or Authorized Representative",
            y=694,
            x=296,
        ),
        _candidate(
            1,
            "company",
            "Northwind Analytics LLC",
            "Employer's Business or Organization Name",
            y=724,
            x=38,
        ),
        _candidate(
            1,
            "address",
            "900 Market Street, San Francisco, CA 94103",
            "Employer's Business or Organization Address",
            y=724,
            x=247,
        ),
        _candidate(3, "first_name", "Sawyer", "Preparer First Name", page_type="preparer", y=265),
        _candidate(3, "last_name", "Reed", "Preparer Last Name", page_type="preparer", y=265, x=41),
        _candidate(
            4,
            "first_name",
            "Xavier",
            "First Name",
            page_type="reverification",
            y=218,
            x=344,
        ),
        _candidate(
            4,
            "last_name",
            "Blake",
            "Last Name",
            page_type="reverification",
            y=218,
            x=145,
        ),
        _candidate(
            4,
            "person",
            "Quincy Hart",
            "Name of Employer or Authorized Representative",
            page_type="reverification",
            y=324,
            x=43,
        ),
        _candidate(1, "date", "12/11/2026", "Today's Date", y=694, x=491),
        _candidate(
            4,
            "date",
            "12/11/2026",
            "Today's Date",
            page_type="reverification",
            y=324,
            x=475,
        ),
    ]
    return candidates


def test_inference_groups_i9_entities_across_pages() -> None:
    candidates = _i9_candidates()
    entities = infer_entities(candidates)
    by_key = {entity.key: entity for entity in entities}

    employee = by_key["employee"]
    assert employee.kind == "person"
    assert employee.pages == [1, 4]
    assert {"first_name", "last_name", "email"} <= {
        member["entity_role"] for member in employee.members
    }
    assert any("across pages" in reason for reason in employee.reasons)

    preparer = by_key["preparer"]
    assert {member["text"] for member in preparer.members} == {"Sawyer", "Reed"}

    employer = by_key["employer_rep"]
    assert {member["text"] for member in employer.members} >= {
        "Quincy Hart, HR Manager",
        "Quincy Hart",
    }

    assert by_key["employee_other_last"].members[0]["text"] == "Hart"
    assert by_key["employer_org"].kind == "organization"

    dates = [entity for entity in entities if entity.kind == "date"]
    assert len(dates) == 1
    assert dates[0].pages == [1, 4]


def test_inference_does_not_merge_different_people_in_one_section() -> None:
    candidates = [
        _candidate(1, "first_name", "Alice", "First Name", y=100),
        _candidate(1, "last_name", "Nguyen", "Last Name", y=100, x=100),
        _candidate(1, "first_name", "Bob", "First Name", y=400),
        _candidate(1, "last_name", "Stone", "Last Name", y=400, x=100),
    ]
    entities = infer_entities(candidates)
    keys = {entity.key for entity in entities}
    assert "employee" in keys
    assert "employee_2" in keys
    assert len([entity for entity in entities if entity.kind == "person"]) == 2


def test_inference_fuzzy_matches_ocr_name_variants() -> None:
    candidates = [
        _candidate(1, "first_name", "Xavier", "First Name", y=100),
        _candidate(1, "last_name", "Blake", "Last Name", y=100, x=100),
        _candidate(
            4,
            "first_name",
            "Xavler",
            "First Name",
            page_type="reverification",
            y=100,
        ),
        _candidate(
            4,
            "last_name",
            "B1ake",
            "Last Name",
            page_type="reverification",
            y=100,
            x=100,
        ),
    ]
    entities = infer_entities(candidates, threshold=0.8)
    employee = next(entity for entity in entities if entity.key == "employee")
    assert employee.pages == [1, 4]
    assert any("fuzzy name match" in reason for reason in employee.reasons)


def test_inference_threshold_keeps_short_name_variants_apart() -> None:
    candidates = [
        _candidate(1, "first_name", "Jon", "First Name", y=100),
        _candidate(1, "last_name", "Smith", "Last Name", y=100, x=100),
        _candidate(
            4,
            "first_name",
            "John",
            "First Name",
            page_type="reverification",
            y=100,
        ),
        _candidate(
            4,
            "last_name",
            "Smith",
            "Last Name",
            page_type="reverification",
            y=100,
            x=100,
        ),
    ]
    separate = infer_entities(candidates, threshold=0.8)
    assert len([entity for entity in separate if entity.kind == "person"]) == 2

    merged = infer_entities(candidates, threshold=0.7)
    assert len([entity for entity in merged if entity.kind == "person"]) == 1


def test_inference_rejects_invalid_threshold() -> None:
    with pytest.raises(ValueError, match="threshold"):
        infer_entities([], threshold=1.5)


def test_inference_annotates_candidates_for_review() -> None:
    candidates = _i9_candidates()
    entities = infer_entities(candidates, existing_keys={"employee"})
    employee = next(entity for entity in entities if entity.key == "employee")
    first = next(member for member in employee.members if member["text"] == "Xavier")
    assert first["entity_key"] == "employee"
    assert first["entity_kind"] == "person"
    assert first["entity_role"] == "first_name"
    assert first["entity_label"] == "Employee"
    assert first["entity_confidence"] == employee.confidence
    assert "matches an existing entity key" in employee.reasons
