"""Accepted PII candidates become config fields."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from formmask_core import PiiCandidate, load_config
from formmask_pii import accept_candidates, candidate_to_field


def _write_config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "form.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _v1(tmp_path: Path) -> Path:
    return _write_config(
        tmp_path,
        {
            "version": 1,
            "name": "legacy",
            "reference": {"pdf": "form.pdf", "page": 1, "dpi": 150},
            "fields": [],
        },
    )


def _v2(tmp_path: Path) -> Path:
    return _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {
                "pdf": "statement.pdf",
                "dpi": 150,
                "pages": {"summary": 1, "transactions": 2},
            },
            "fields": [],
        },
    )


def _candidate(**overrides) -> PiiCandidate:
    payload = {
        "page": 2,
        "text": "1234 5678 9012",
        "pii_type": "account",
        "confidence": 0.75,
        "box": [10, 20, 110, 32],
        "box_source": [10, 20, 110, 32],
        "box_target": [12, 22, 112, 34],
        "box_ref": [200, 300, 300, 312],
        "page_type": "transactions",
    }
    payload.update(overrides)
    return PiiCandidate(**payload)


def test_v1_candidate_field_uses_page_and_generator(tmp_path: Path) -> None:
    path = _v1(tmp_path)
    config = load_config(path)
    row = candidate_to_field(_candidate(), name="pii_account", config=config)

    assert row["page"] == 2
    assert "page_type" not in row
    assert row["box"] == [200.0, 300.0, 300.0, 312.0]
    assert row["generator"] == {"type": "digits", "groups": [4, 4, 4], "separator": " "}
    assert row["source"] == "auto_pii"
    assert row["pii_type"] == "account"


def test_v2_candidate_field_pins_the_detected_page(tmp_path: Path) -> None:
    path = _v2(tmp_path)
    config = load_config(path)
    row = candidate_to_field(_candidate(), name="pii_account", config=config)

    assert row["page_type"] == "transactions"
    assert row["page"] == 2


def test_v1_reference_scan_targets_page_one(tmp_path: Path) -> None:
    path = _v1(tmp_path)
    config = load_config(path)
    row = candidate_to_field(
        _candidate(page=2, scan_source="reference"),
        name="pii_account",
        config=config,
    )

    assert row["page"] == 1


def test_v2_reference_scan_fans_out_by_page_type(tmp_path: Path) -> None:
    path = _v2(tmp_path)
    config = load_config(path)
    row = candidate_to_field(
        _candidate(page=2, scan_source="reference"),
        name="pii_account",
        config=config,
    )

    assert row["page_type"] == "transactions"
    assert "page" not in row


def test_reference_pages_shape_uses_v2_routing(tmp_path: Path) -> None:
    path = _write_config(
        tmp_path,
        {
            "version": 1,
            "name": "mixed",
            "reference": {
                "pdf": "statement.pdf",
                "page": 1,
                "dpi": 150,
                "pages": {"summary": 1, "transactions": 2},
            },
            "fields": [],
        },
    )
    config = load_config(path)
    row = candidate_to_field(_candidate(page=3), name="pii_account", config=config)

    assert row["page_type"] == "transactions"
    assert row["page"] == 3


def test_v2_accept_keeps_equal_values_on_different_pages(tmp_path: Path) -> None:
    path = _v2(tmp_path)
    accepted, skipped = accept_candidates(
        path,
        [
            _candidate(page=3),
            _candidate(page=5),
        ],
    )

    assert skipped == []
    assert [row["page"] for row in accepted] == [3, 5]
    assert [field.page for field in load_config(path).fields] == [3, 5]

    again, duplicate = accept_candidates(path, [_candidate(page=3)])
    assert again == []
    assert len(duplicate) == 1
    assert len(load_config(path).fields) == 2


def test_candidate_without_reference_box_is_rejected(tmp_path: Path) -> None:
    config = load_config(_v1(tmp_path))
    with pytest.raises(ValueError, match="reference-page box"):
        candidate_to_field(_candidate(box_ref=[]), name="x", config=config)


def test_accept_appends_valid_fields_and_skips_duplicates(tmp_path: Path) -> None:
    path = _v1(tmp_path)
    accepted, skipped = accept_candidates(path, [_candidate()])

    assert skipped == []
    assert [row["name"] for row in accepted] == ["pii_account"]
    loaded = load_config(path)
    assert len(loaded.fields) == 1
    assert loaded.fields[0].source == "auto_pii"
    assert loaded.fields[0].pii_type == "account"
    assert loaded.fields[0].box == [200.0, 300.0, 300.0, 312.0]

    again, duplicate = accept_candidates(path, [_candidate()])
    assert again == []
    assert len(duplicate) == 1
    assert len(load_config(path).fields) == 1


def test_accept_generates_unique_names(tmp_path: Path) -> None:
    path = _v1(tmp_path)
    first, _ = accept_candidates(path, [_candidate()])
    second, _ = accept_candidates(path, [_candidate(box_ref=[210, 300, 310, 312])])

    assert first[0]["name"] == "pii_account"
    assert second[0]["name"] == "pii_account_2"


def test_accept_skips_near_duplicate_reference_box(tmp_path: Path) -> None:
    path = _v1(tmp_path)
    accept_candidates(path, [_candidate(box_ref=[200.0, 300.0, 300.0, 312.0])])
    again, skipped = accept_candidates(
        path,
        [_candidate(box_ref=[200.4, 300.3, 299.8, 311.9])],
    )

    assert again == []
    assert len(skipped) == 1
    assert len(load_config(path).fields) == 1
