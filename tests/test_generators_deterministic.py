"""Test 5: deterministic value generators."""

import re
from datetime import date, datetime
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


def test_keyed_entity_components_are_coherent() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    first = generate_value(
        "employee_first_name", {"type": "first_name", "key": "employee"}, cache
    )
    last = generate_value(
        "employee_last_name", {"type": "last_name", "key": "employee"}, cache
    )
    full = generate_value(
        "employee_person_name", {"type": "person_name", "key": "employee"}, cache
    )
    assert full == f"{first} {last}"

    email = generate_value("employee_email", {"type": "email", "key": "employee"}, cache)
    assert first.lower() in email
    assert last.lower() in email

    phone = generate_value("employee_phone", {"type": "phone", "key": "employee"}, cache)
    assert phone == generate_value(
        "employee_phone_copy", {"type": "phone", "key": "employee"}, cache
    )

    address = generate_value(
        "employee_address", {"type": "address", "key": "employee"}, cache
    )
    city = generate_value("employee_city", {"type": "city", "key": "employee"}, cache)
    state = generate_value("employee_state", {"type": "state", "key": "employee"}, cache)
    zipcode = generate_value("employee_zip", {"type": "zip", "key": "employee"}, cache)
    assert f"{city}, {state} {zipcode}" in address


def test_keyed_entity_is_independent_of_processing_order() -> None:
    seed = seed_for("cfg", "a.pdf", 1)
    first_then_last = ValueCache(seed)
    last_then_first = ValueCache(seed)
    first = generate_value(
        "first", {"type": "first_name", "key": "employee"}, first_then_last
    )
    last = generate_value(
        "last", {"type": "last_name", "key": "employee"}, first_then_last
    )
    other_last = generate_value(
        "last", {"type": "last_name", "key": "employee"}, last_then_first
    )
    other_first = generate_value(
        "first", {"type": "first_name", "key": "employee"}, last_then_first
    )
    assert (first, last) == (other_first, other_last)


def test_template_generator_renders_entity_attributes() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    first = generate_value(
        "employee_first", {"type": "first_name", "key": "employee"}, cache
    )
    last = generate_value(
        "employee_last", {"type": "last_name", "key": "employee"}, cache
    )
    rendered = generate_value(
        "display",
        {
            "type": "template",
            "key": "employee",
            "template": "{last}, {first} ({email})",
        },
        cache,
    )
    assert rendered.startswith(f"{last}, {first} (")
    assert "@" in rendered


def test_template_date_uses_field_format() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    rendered = generate_value(
        "display",
        {
            "type": "template",
            "key": "employee",
            "template": "{date:%Y-%m-%d}",
        },
        cache,
    )
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", rendered)


def test_keyed_dates_share_one_value_across_formats() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    iso = generate_value(
        "sign_date",
        {"type": "date", "key": "signature_date", "format": "%Y-%m-%d"},
        cache,
    )
    long = generate_value(
        "sign_date_long",
        {"type": "date", "key": "signature_date", "format": "%B %d, %Y"},
        cache,
    )
    assert date.fromisoformat(iso) == datetime.strptime(long, "%B %d, %Y").date()


def test_template_attribute_lists_stay_in_sync() -> None:
    from formmask_core.config import TEMPLATE_ATTRIBUTES as CORE_ATTRIBUTES

    assert CORE_ATTRIBUTES == values_module.TEMPLATE_ATTRIBUTES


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
