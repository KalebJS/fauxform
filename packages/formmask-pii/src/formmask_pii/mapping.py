"""Map PII types to formmask generator configs."""

from __future__ import annotations

from typing import Any

_GENERATORS: dict[str, dict[str, Any]] = {
    "email": {"type": "email"},
    "ssn": {"type": "digits", "groups": [3, 2, 4], "separator": "-"},
    "phone": {"type": "phone"},
    "account": {"type": "digits", "groups": [4, 4, 4], "separator": " "},
    "date": {"type": "date", "format": "auto"},
    "person": {"type": "person_name"},
    "person_name": {"type": "person_name"},
    "first_name": {"type": "first_name"},
    "last_name": {"type": "last_name"},
    "middle_initial": {"type": "initial"},
    "address": {"type": "address"},
    "city": {"type": "city"},
    "state": {"type": "state"},
    "city_state_zip": {"type": "city_state_zip"},
    "zip": {"type": "digits", "groups": [5], "separator": ""},
    "apt": {"type": "pick", "choices": ["1A", "2B", "3C", "4D"]},
    "company": {"type": "company"},
}


def generator_for_pii_type(pii_type: str) -> dict[str, Any]:
    return dict(_GENERATORS.get(pii_type, {"type": "blank"}))
