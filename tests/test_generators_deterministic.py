"""Test 5: deterministic value generators."""

import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from formmask_core import load_config
from formmask_generators import ValueCache, generate_value, seed_for
from formmask_generators import values as values_module


def test_generators_deterministic() -> None:
    seed1 = seed_for("cfg", "a.pdf", 1)
    seed2 = seed_for("cfg", "b.pdf", 1)

    c1a = ValueCache(seed1)
    c1b = ValueCache(seed1)
    c2 = ValueCache(seed2)

    gen_name = {"type": "person_name", "key": "holder"}
    assert generate_value("holder_name", gen_name, c1a) == generate_value("holder_name", gen_name, c1b)
    assert generate_value("holder_name", gen_name, c1a) != generate_value("holder_name", gen_name, c2)

    # Digits respects group widths; defaults to "-" when no old text.
    g = {"type": "digits", "groups": [3, 3, 4]}
    v = generate_value("acct", g, ValueCache(seed1))
    parts = v.split("-")
    assert [len(p) for p in parts] == [3, 3, 4]

    # Date respects format.
    g = {"type": "date", "format": "%Y-%m-%d", "min_age": 20, "max_age": 30}
    v = generate_value("dob", g, ValueCache(seed1))
    assert len(v) == 10 and v[4] == "-" and v[7] == "-"


def test_digits_auto_format_preserves_pattern() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    # Dashes.
    g = {"type": "digits", "groups": [4, 4, 4]}
    v = generate_value("acct", g, cache, old_text="4417-2280-9931")
    assert re.fullmatch(r"\d{4}-\d{4}-\d{4}", v)
    # Spaces.
    v = generate_value("acct2", g, cache, old_text="9142 8704 2135")
    assert re.fullmatch(r"\d{4} \d{4} \d{4}", v)


def test_digits_defaults_to_dash_when_no_old_text() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    g = {"type": "digits", "groups": [4, 4, 4]}
    v = generate_value("acct", g, cache, old_text="")
    assert re.fullmatch(r"\d{4}-\d{4}-\d{4}", v)
    # Explicit separator overrides the default.
    g = {"type": "digits", "groups": [4, 4, 4], "separator": " "}
    v = generate_value("acct2", g, cache, old_text="")
    assert re.fullmatch(r"\d{4} \d{4} \d{4}", v)


def test_location_and_initial_generators() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))

    city = generate_value("city", {"type": "city"}, cache)
    assert city in values_module.CITIES

    state = generate_value("state", {"type": "state"}, cache)
    assert state in values_module.STATES

    combined = generate_value("location", {"type": "city_state_zip"}, cache)
    assert re.fullmatch(r".+, [A-Z]{2} \d{5}", combined)

    initial = generate_value("initial", {"type": "initial"}, cache)
    assert re.fullmatch(r"[A-Z]", initial)


def test_date_auto_format_preserves_pattern() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    g = {"type": "date", "format": "auto", "min_age": 21, "max_age": 80}
    v = generate_value("dob", g, cache, old_text="1987-04-12")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)
    v = generate_value("dob2", g, cache, old_text="05/28/1975")
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", v)


def test_date_uses_fixed_reference_date() -> None:
    seed = seed_for("cfg", "a.pdf", 1)
    g = {"type": "date", "format": "%Y-%m-%d", "min_age": 21, "max_age": 80}

    first = generate_value("dob", g, ValueCache(seed))
    second = generate_value("dob", g, ValueCache(seed))
    assert first == second

    generated = date.fromisoformat(first)
    latest = values_module._birth_date(values_module.DATE_REFERENCE, 21)
    earliest = values_module._birth_date(values_module.DATE_REFERENCE, 80)
    assert earliest <= generated <= latest


def test_birth_date_clamps_leap_day() -> None:
    assert values_module._birth_date(date(2024, 2, 29), 1) == date(2023, 2, 28)
    assert values_module._birth_date(date(2024, 2, 29), 4) == date(2020, 2, 29)


def test_generator_without_type_is_blank() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    assert generate_value("field", {}, cache) == ""
    assert generate_value("field", {"key": "shared"}, cache) == ""


def test_generator_must_be_a_mapping(tmp_path: Path) -> None:
    config = tmp_path / "bad_generator.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "bad-generator",
                "reference": {"pdf": "form.pdf", "dpi": 150, "pages": {"page_1": 1}},
                "fields": [
                    {
                        "name": "field",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [10, 10, 100, 40],
                        "generator": [],
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="generator for field 'field' must be a mapping"):
        load_config(config)
