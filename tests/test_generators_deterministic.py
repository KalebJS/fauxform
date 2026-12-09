"""Test 5: deterministic value generators."""

import re

from formmask_generators import ValueCache, generate_value, seed_for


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


def test_date_auto_format_preserves_pattern() -> None:
    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    g = {"type": "date", "format": "auto", "min_age": 21, "max_age": 80}
    v = generate_value("dob", g, cache, old_text="1987-04-12")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)
    v = generate_value("dob2", g, cache, old_text="05/28/1975")
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", v)
