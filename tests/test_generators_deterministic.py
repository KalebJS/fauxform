"""Test 5: deterministic value generators."""

from formmask.generators import ValueCache, generate_value, seed_for


def test_generators_deterministic() -> None:
    seed1 = seed_for("cfg", "a.pdf", 1)
    seed2 = seed_for("cfg", "b.pdf", 1)

    c1a = ValueCache(seed1)
    c1b = ValueCache(seed1)
    c2 = ValueCache(seed2)

    gen_name = {"type": "person_name", "key": "holder"}
    assert generate_value("holder_name", gen_name, c1a) == generate_value("holder_name", gen_name, c1b)
    assert generate_value("holder_name", gen_name, c1a) != generate_value("holder_name", gen_name, c2)

    # Digits respects group widths.
    g = {"type": "digits", "groups": [3, 3, 4]}
    v = generate_value("acct", g, ValueCache(seed1))
    parts = v.split()
    assert [len(p) for p in parts] == [3, 3, 4]

    # Date respects format.
    g = {"type": "date", "format": "%Y-%m-%d", "min_age": 20, "max_age": 30}
    v = generate_value("dob", g, ValueCache(seed1))
    assert len(v) == 10 and v[4] == "-" and v[7] == "-"
