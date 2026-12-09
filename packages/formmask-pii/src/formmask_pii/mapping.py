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
}


def generator_for_pii_type(pii_type: str) -> dict[str, Any]:
    return dict(_GENERATORS.get(pii_type, {"type": "blank"}))
