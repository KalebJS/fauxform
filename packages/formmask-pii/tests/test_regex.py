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


def test_regex_detector_maps_word_boxes() -> None:
    candidates = RegexDetector().detect(
        "Email alice@example.com",
        page=1,
        words=[("Email", [10, 10, 40, 22]), ("alice@example.com", [50, 10, 150, 22])],
    )
    assert len(candidates) == 1
    assert candidates[0].box == [50, 10, 150, 22]
    assert candidates[0].box_source == [50, 10, 150, 22]
    assert candidates[0].box_ref == []


def test_regex_detector_maps_duplicate_values_to_their_own_boxes() -> None:
    text = "Account 1234 5678 9012, backup 1234 5678 9012"
    words = [
        ("Account", [10, 10, 60, 22]),
        ("1234", [70, 10, 100, 22]),
        ("5678", [105, 10, 135, 22]),
        ("9012", [140, 10, 170, 22]),
        ("backup", [10, 40, 60, 52]),
        ("1234", [70, 40, 100, 52]),
        ("5678", [105, 40, 135, 52]),
        ("9012", [140, 40, 170, 52]),
    ]

    accounts = [
        candidate
        for candidate in RegexDetector().detect(text, page=1, words=words)
        if candidate.pii_type == "account"
    ]

    assert len(accounts) == 2
    assert accounts[0].box == [70, 10, 170, 22]
    assert accounts[1].box == [70, 40, 170, 52]


def test_regex_detector_finds_comb_spaced_ssn() -> None:
    text = "U.S. Social Security Number\n9 8 7 6 5 4 3 2 1"
    words = [
        ("U.S.", [10, 10, 30, 22]),
        ("Social", [35, 10, 65, 22]),
        ("Security", [70, 10, 110, 22]),
        ("Number", [115, 10, 150, 22]),
    ]
    words.extend(
        (str(9 - index), [10 + 8 * index, 24, 16 + 8 * index, 36])
        for index in range(9)
    )

    candidates = RegexDetector().detect(text, page=1, words=words)
    ssn = next(candidate for candidate in candidates if candidate.pii_type == "ssn")

    assert ssn.text == "9 8 7 6 5 4 3 2 1"
    assert ssn.box == [10.0, 24.0, 80.0, 36.0]


def test_regex_detector_finds_zip_and_street_address() -> None:
    candidates = RegexDetector().detect(
        "Ship to 900 Market Street, San Francisco, CA 94103",
        page=1,
    )
    by_type = {candidate.pii_type: candidate.text for candidate in candidates}

    assert by_type["address"] == "900 Market Street"
    assert by_type["zip"] == "94103"


def test_regex_detector_does_not_split_a_longer_digit_run() -> None:
    candidates = RegexDetector().detect(
        "Account 1234 5678 9012 and phone 503-555-0147",
        page=1,
    )
    assert {candidate.pii_type for candidate in candidates} == {"account", "phone"}


def test_regex_detector_ignores_alphanumeric_five_digit_runs() -> None:
    candidates = RegexDetector().detect("Catalog number 10231X", page=1)
    assert not any(candidate.pii_type == "zip" for candidate in candidates)


def test_generator_mapping_is_a_copy() -> None:
    generator = generator_for_pii_type("email")
    assert generator == {"type": "email"}

    generator["type"] = "blank"
    assert generator_for_pii_type("email") == {"type": "email"}
    assert generator_for_pii_type("unknown") == {"type": "blank"}


def test_generator_mapping_covers_form_types() -> None:
    assert generator_for_pii_type("zip") == {
        "type": "digits",
        "groups": [5],
        "separator": "",
    }
    assert generator_for_pii_type("address") == {"type": "address"}
    assert generator_for_pii_type("city") == {"type": "city"}
    assert generator_for_pii_type("state") == {"type": "state"}
    assert generator_for_pii_type("city_state_zip") == {"type": "city_state_zip"}
    assert generator_for_pii_type("first_name") == {"type": "first_name"}
    assert generator_for_pii_type("last_name") == {"type": "last_name"}
    assert generator_for_pii_type("middle_initial") == {"type": "initial"}
