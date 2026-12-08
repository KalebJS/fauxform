"""Deterministic value generators and value consistency cache."""

from __future__ import annotations

import base64
import hashlib
import io
import random
import re
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw

FIRST_NAMES = [
    "James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael",
    "Linda", "William", "Elizabeth", "David", "Barbara", "Richard", "Susan",
    "Joseph", "Jessica", "Thomas", "Sarah", "Charles", "Karen", "Christopher",
    "Nancy", "Daniel", "Lisa", "Matthew", "Betty", "Anthony", "Margaret",
    "Mark", "Sandra", "Kaleb", "Jordan", "Alex", "Taylor", "Morgan", "Casey",
    "Riley", "Quinn", "Avery", "Peyton",
]

LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez",
    "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark",
    "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King",
    "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green",
    "Adams", "Nelson", "Baker", "Hall", "Rivera", "Campbell", "Mitchell",
    "Carter", "Roberts", "Alvarez", "Castillo", "Gomez", "Murray", "Dixon",
]

EMAIL_DOMAINS = [
    "example.com", "mail.test", "inbox.local", "demo.org", "acme.io",
]

COMPANY_SUFFIXES = ["Inc.", "LLC", "Ltd.", "Co.", "Group", "Services"]

STREET_NAMES = [
    "Maple", "Oak", "Pine", "Cedar", "Elm", "Washington", "Lake", "Hill",
    "Main", "Broadway", "First", "Second", "Third", "Park", "Ridge",
]

STREET_TYPES = ["St", "Ave", "Blvd", "Rd", "Ln", "Dr", "Way", "Pl"]

CITIES = [
    "Springfield", "Franklin", "Greenville", "Bristol", "Clinton",
    "Fairview", "Salem", "Madison", "Georgetown", "Arlington", "Jackson",
    "Burlington", "Manchester", "Milton", "Riverside", "Lexington",
]

STATES = ["CA", "TX", "FL", "NY", "PA", "IL", "OH", "GA", "NC", "MI"]


def _split_name(full: str) -> tuple[str, str]:
    parts = full.split()
    if len(parts) == 1:
        return parts[0], LAST_NAMES[0]
    return parts[0], parts[-1]


@dataclass
class ValueCache:
    doc_seed: str
    _cache: dict[str, Any] = field(default_factory=dict, repr=False)

    def get(
        self,
        field_name: str,
        generator: dict[str, Any],
        maker: Callable[[random.Random], Any],
    ) -> Any:
        key_name = generator.get("key")
        cache_key = key_name if key_name is not None else f"{generator['type']}:{field_name}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        r = random.Random(self.doc_seed + "|" + cache_key)
        value = maker(r)
        self._cache[cache_key] = value
        return value


def _make_name(r: random.Random) -> str:
    return f"{r.choice(FIRST_NAMES)} {r.choice(LAST_NAMES)}"


def _make_first_name(r: random.Random) -> str:
    return r.choice(FIRST_NAMES)


def _make_last_name(r: random.Random) -> str:
    return r.choice(LAST_NAMES)


def _make_email(r: random.Random) -> str:
    first = _make_first_name(r).lower()
    last = _make_last_name(r).lower()
    sep = r.choice([".", "_", ""])
    num = r.randint(1, 999)
    return f"{first}{sep}{last}{num}@{r.choice(EMAIL_DOMAINS)}"


def _make_phone(r: random.Random) -> str:
    area = r.randint(200, 999)
    prefix = r.randint(200, 999)
    line = r.randint(0, 9999)
    return f"({area}) {prefix:03d}-{line:04d}"


def _detect_digit_pattern(text: str) -> tuple[list[int], str]:
    """Detect group widths and separator from a digit string."""
    if not text:
        return [4], " "
    # Most frequent non-digit character is the separator.
    counts: dict[str, int] = {}
    for ch in text:
        if not ch.isdigit():
            counts[ch] = counts.get(ch, 0) + 1
    if counts:
        separator = max(counts, key=counts.get)
    else:
        separator = " "
    parts = text.split(separator)
    groups = [len(part) for part in parts]
    return groups, separator


def _make_digits(r: random.Random, groups: list[int], separator: str) -> str:
    chars = []
    for length in groups:
        chars.append("".join(r.choice(string.digits) for _ in range(length)))
    return separator.join(chars)


_DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%Y%m%d",
)


def _detect_date_format(text: str) -> str | None:
    from datetime import datetime

    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            datetime.strptime(text.strip(), fmt)
            return fmt
        except ValueError:
            continue
    return None


def _make_date(r: random.Random, fmt: str, min_age: int, max_age: int) -> str:
    from datetime import date, timedelta

    today = date.today()
    max_birth = today.replace(year=today.year - min_age)
    min_birth = today.replace(year=today.year - max_age)
    days = (max_birth - min_birth).days
    birth = min_birth + timedelta(days=r.randint(0, max(days, 0)))
    return birth.strftime(fmt)


def _make_address(r: random.Random) -> str:
    number = r.randint(100, 9999)
    street = f"{r.choice(STREET_NAMES)} {r.choice(STREET_TYPES)}"
    city = r.choice(CITIES)
    state = r.choice(STATES)
    zipcode = f"{r.randint(10000, 99999)}"
    return f"{number} {street}, {city}, {state} {zipcode}"


def _make_company(r: random.Random) -> str:
    return f"{r.choice(LAST_NAMES)} {r.choice(STREET_NAMES)} {r.choice(COMPANY_SUFFIXES)}"


def _make_pick(r: random.Random, choices: list[Any]) -> Any:
    return r.choice(choices)


def _make_constant(_r: random.Random, value: Any) -> Any:
    return value


def _make_blank(_r: random.Random) -> str:
    return ""


def generate_value(field_name: str, generator: dict[str, Any], cache: ValueCache, old_text: str = "") -> str:
    gtype = generator.get("type", "blank")
    makers: dict[str, Callable[[random.Random], Any]] = {
        "person_name": _make_name,
        "first_name": _make_first_name,
        "last_name": _make_last_name,
        "email": _make_email,
        "phone": _make_phone,
        "address": _make_address,
        "company": _make_company,
        "blank": _make_blank,
    }
    if gtype == "digits":
        separator_cfg = generator.get("separator", "auto")
        groups_cfg = generator.get("groups")
        if separator_cfg == "auto" or groups_cfg is None:
            detected_groups, detected_sep = _detect_digit_pattern(old_text)
            groups = groups_cfg if groups_cfg is not None else detected_groups
            if separator_cfg == "auto":
                # Default to "-" when there is no old value to mimic.
                separator = detected_sep if old_text else "-"
            else:
                separator = separator_cfg
        else:
            groups = groups_cfg
            separator = separator_cfg
        return str(cache.get(field_name, generator, lambda r: _make_digits(r, groups, separator)))
    if gtype == "date":
        fmt_cfg = generator.get("format", "auto")
        if old_text:
            # Preserve the original punctuation pattern when the old value is known.
            fmt = _detect_date_format(old_text) or (fmt_cfg if fmt_cfg != "auto" else "%m/%d/%Y")
        else:
            fmt = fmt_cfg if fmt_cfg != "auto" else "%m/%d/%Y"
        min_age = int(generator.get("min_age", 18))
        max_age = int(generator.get("max_age", 90))
        return str(cache.get(field_name, generator, lambda r: _make_date(r, fmt, min_age, max_age)))
    if gtype == "pick":
        choices = generator.get("choices", [""])
        return str(cache.get(field_name, generator, lambda r: _make_pick(r, choices)))
    if gtype == "constant":
        value = generator.get("value", "")
        return str(cache.get(field_name, generator, lambda _r: _make_constant(_r, value)))
    if gtype == "signature_scribble":
        return "__signature__"
    maker = makers.get(gtype)
    if maker is None:
        return ""
    return str(cache.get(field_name, generator, maker))


def make_signature_image(width: int = 240, height: int = 80, seed: str = "sig") -> Image.Image:
    """Return a procedurally drawn transparent signature PNG."""
    r = random.Random(seed)
    img = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    points = [(r.randint(10, width - 10), r.randint(10, height - 10))]
    for _ in range(12):
        points.append((r.randint(10, width - 10), r.randint(10, height - 10)))
    for i in range(len(points) - 1):
        draw.line([points[i], points[i + 1]], fill=(0, 0, 0, 230), width=2)
    return img


def seed_for(config_name: str, input_name: str, run_seed: int | str) -> str:
    """Deterministic document seed."""
    base = f"{config_name}:{input_name}:{run_seed}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()
