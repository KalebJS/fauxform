"""Deterministic value generators and value consistency cache."""

from __future__ import annotations

import hashlib
import random
import string
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from PIL import Image, ImageDraw

TEMPLATE_ATTRIBUTES = frozenset(
    {
        "first",
        "first_name",
        "fname",
        "last",
        "last_name",
        "lname",
        "middle",
        "middle_initial",
        "mname",
        "full_name",
        "name",
        "email",
        "phone",
        "address",
        "street",
        "city",
        "state",
        "zip",
        "city_state_zip",
        "company",
        "apt",
        "date",
    }
)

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


def _key_of(generator: dict[str, Any]) -> str | None:
    raw = generator.get("key")
    if raw is None:
        return None
    key = str(raw).strip()
    return key or None


def _entity_seed(doc_seed: str, key: str, slot: str) -> str:
    return f"{doc_seed}|entity|{key}|{slot}"


@dataclass
class ValueCache:
    """Document-scoped deterministic values.

    A generator ``key`` is an entity key.  Keyed person, contact, address and
    date generators read from one entity record so repeated fields stay
    coherent; unkeyed fields keep the historical per-field behavior.
    """

    doc_seed: str
    field_generators: list[dict[str, Any]] = field(default_factory=list, repr=False)
    _cache: dict[str, Any] = field(default_factory=dict, repr=False)
    _entities: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _dates: dict[str, date] = field(default_factory=dict, repr=False)
    _date_options: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        # Resolve keyed date options from the config order so a single-page
        # ``mask`` stage uses the same date as a full-document run.
        for generator in self.field_generators:
            key = _key_of(generator)
            if key is None or generator.get("type") != "date":
                continue
            options = (
                int(generator.get("min_age", 18)),
                int(generator.get("max_age", 90)),
            )
            self._date_options.setdefault(key, options)

    def get(
        self,
        field_name: str,
        generator: dict[str, Any],
        maker: Callable[[random.Random], Any],
    ) -> Any:
        key_name = _key_of(generator)
        gtype = generator.get("type", "blank")
        # Literal generators keep their own slot inside an entity key so a
        # keyed constant/pick/digits field cannot collide with another type.
        cache_key = (
            f"{gtype}:{key_name}"
            if key_name is not None
            else f"{gtype}:{field_name}"
        )
        if cache_key in self._cache:
            return self._cache[cache_key]
        r = random.Random(self.doc_seed + "|" + cache_key)
        value = maker(r)
        self._cache[cache_key] = value
        return value

    def entity(self, key: str) -> dict[str, Any]:
        """Return the deterministic attribute record for one entity key."""
        cached = self._entities.get(key)
        if cached is not None:
            return cached

        person = random.Random(_entity_seed(self.doc_seed, key, "person"))
        first_name = person.choice(FIRST_NAMES)
        last_name = person.choice(LAST_NAMES)
        middle_initial = person.choice(string.ascii_uppercase)

        email_r = random.Random(_entity_seed(self.doc_seed, key, "email"))
        separator = email_r.choice([".", "_", ""])
        email = (
            f"{first_name.lower()}{separator}{last_name.lower()}"
            f"{email_r.randint(1, 999)}@{email_r.choice(EMAIL_DOMAINS)}"
        )

        address = random.Random(_entity_seed(self.doc_seed, key, "address"))
        number = address.randint(100, 9999)
        street = f"{address.choice(STREET_NAMES)} {address.choice(STREET_TYPES)}"
        city = address.choice(CITIES)
        state = address.choice(STATES)
        zipcode = f"{address.randint(10000, 99999)}"

        phone_r = random.Random(_entity_seed(self.doc_seed, key, "phone"))
        phone = (
            f"({phone_r.randint(200, 999)}) "
            f"{phone_r.randint(200, 999):03d}-{phone_r.randint(0, 9999):04d}"
        )

        company_r = random.Random(_entity_seed(self.doc_seed, key, "company"))
        company = (
            f"{company_r.choice(LAST_NAMES)} {company_r.choice(STREET_NAMES)} "
            f"{company_r.choice(COMPANY_SUFFIXES)}"
        )

        apt_r = random.Random(_entity_seed(self.doc_seed, key, "apt"))
        apt = apt_r.choice(["1A", "2B", "3C", "4D", "5E", "6F"])

        full_name = f"{first_name} {last_name}"
        street_line = f"{number} {street}"
        city_state_zip = f"{city}, {state} {zipcode}"
        record = {
            "first": first_name,
            "first_name": first_name,
            "fname": first_name,
            "last": last_name,
            "last_name": last_name,
            "lname": last_name,
            "middle": middle_initial,
            "middle_initial": middle_initial,
            "mname": middle_initial,
            "full_name": full_name,
            "name": full_name,
            "email": email,
            "phone": phone,
            "address": f"{street_line}, {city_state_zip}",
            "street": street_line,
            "city": city,
            "state": state,
            "zip": zipcode,
            "city_state_zip": city_state_zip,
            "company": company,
            "apt": apt,
        }
        self._entities[key] = record
        return record

    def date_for(
        self,
        field_name: str,
        generator: dict[str, Any],
        min_age: int,
        max_age: int,
    ) -> date:
        """Return one canonical date per key or field, independent of format."""
        key = _key_of(generator)
        cache_key = key if key is not None else f"date:{field_name}"
        cached = self._dates.get(cache_key)
        if cached is not None:
            return cached
        if key is not None:
            minimum, maximum = self._date_options.get(key, (min_age, max_age))
            self._date_options.setdefault(key, (minimum, maximum))
            min_age, max_age = minimum, maximum
        r = random.Random(self.doc_seed + "|" + cache_key)
        value = _make_date_value(r, min_age, max_age)
        self._dates[cache_key] = value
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

# Fixed reference date for generated birth dates.  Values must not depend on
# the wall clock, or the same seed would produce different output each day.
DATE_REFERENCE = date(2020, 1, 1)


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


def _birth_date(reference: date, years: int) -> date:
    """Return ``reference`` shifted back by ``years``, clamping Feb 29."""
    try:
        return reference.replace(year=reference.year - years)
    except ValueError:
        return reference.replace(year=reference.year - years, day=28)


def _make_date_value(
    r: random.Random,
    min_age: int,
    max_age: int,
    reference: date | None = None,
) -> date:
    anchor = reference or DATE_REFERENCE
    max_birth = _birth_date(anchor, min_age)
    min_birth = _birth_date(anchor, max_age)
    if min_birth > max_birth:
        min_birth, max_birth = max_birth, min_birth
    days = (max_birth - min_birth).days
    return min_birth + timedelta(days=r.randint(0, max(days, 0)))


def _make_date(
    r: random.Random,
    fmt: str,
    min_age: int,
    max_age: int,
    reference: date | None = None,
) -> str:
    return _make_date_value(r, min_age, max_age, reference).strftime(fmt)


def _make_address(r: random.Random) -> str:
    number = r.randint(100, 9999)
    street = f"{r.choice(STREET_NAMES)} {r.choice(STREET_TYPES)}"
    city = r.choice(CITIES)
    state = r.choice(STATES)
    zipcode = f"{r.randint(10000, 99999)}"
    return f"{number} {street}, {city}, {state} {zipcode}"


def _make_company(r: random.Random) -> str:
    return f"{r.choice(LAST_NAMES)} {r.choice(STREET_NAMES)} {r.choice(COMPANY_SUFFIXES)}"


def _make_city(r: random.Random) -> str:
    return r.choice(CITIES)


def _make_state(r: random.Random) -> str:
    return r.choice(STATES)


def _make_city_state_zip(r: random.Random) -> str:
    return f"{r.choice(CITIES)}, {r.choice(STATES)} {r.randint(10000, 99999)}"


def _make_street(r: random.Random) -> str:
    return f"{r.randint(100, 9999)} {r.choice(STREET_NAMES)} {r.choice(STREET_TYPES)}"


def _make_zip(r: random.Random) -> str:
    return f"{r.randint(10000, 99999)}"


def _make_apt(r: random.Random) -> str:
    return r.choice(["1A", "2B", "3C", "4D", "5E", "6F"])


def _make_initial(r: random.Random) -> str:
    return r.choice(string.ascii_uppercase)


def _make_pick(r: random.Random, choices: list[Any]) -> Any:
    return r.choice(choices)


def _make_constant(_r: random.Random, value: Any) -> Any:
    return value


def _make_blank(_r: random.Random) -> str:
    return ""


_ENTITY_ATTRIBUTE_BY_GENERATOR = {
    "person_name": "full_name",
    "first_name": "first_name",
    "last_name": "last_name",
    "initial": "middle_initial",
    "email": "email",
    "phone": "phone",
    "address": "address",
    "street": "street",
    "city": "city",
    "state": "state",
    "zip": "zip",
    "city_state_zip": "city_state_zip",
    "company": "company",
    "apt": "apt",
}


def _template_field_names(template: str) -> set[str]:
    names: set[str] = set()
    for _, field_name, _, _ in string.Formatter().parse(template):
        if not field_name:
            continue
        base = field_name.split("[", 1)[0].split(".", 1)[0]
        if base:
            names.add(base)
    return names


def _render_template(
    field_name: str,
    template: str,
    cache: ValueCache,
    key: str,
    min_age: int,
    max_age: int,
) -> str:
    values: dict[str, Any] = dict(cache.entity(key))
    if "date" in _template_field_names(template):
        values["date"] = cache.date_for(
            field_name,
            {"type": "date", "key": key},
            min_age,
            max_age,
        )
    try:
        return template.format_map(values)
    except (KeyError, ValueError, AttributeError) as exc:
        raise ValueError(
            f"field {field_name} template references an unknown entity "
            f"attribute: {exc}"
        ) from exc


def generate_value(field_name: str, generator: dict[str, Any], cache: ValueCache, old_text: str = "") -> str:
    gtype = generator.get("type", "blank")
    key = _key_of(generator)
    min_age = int(generator.get("min_age", 18))
    max_age = int(generator.get("max_age", 90))

    if gtype == "template":
        template = generator.get("template")
        if not isinstance(template, str) or not template.strip():
            return ""
        if key is None:
            raise ValueError(
                f"field {field_name} uses a template generator without an entity key"
            )
        return _render_template(field_name, template, cache, key, min_age, max_age)

    if gtype == "date":
        fmt_cfg = generator.get("format", "auto")
        if old_text:
            # Preserve the original punctuation pattern when the old value is known.
            fmt = _detect_date_format(old_text) or (fmt_cfg if fmt_cfg != "auto" else "%m/%d/%Y")
        else:
            fmt = fmt_cfg if fmt_cfg != "auto" else "%m/%d/%Y"
        return cache.date_for(field_name, generator, min_age, max_age).strftime(fmt)

    if key is not None:
        attribute = _ENTITY_ATTRIBUTE_BY_GENERATOR.get(gtype)
        if attribute is not None:
            return str(cache.entity(key)[attribute])

    makers: dict[str, Callable[[random.Random], Any]] = {
        "person_name": _make_name,
        "first_name": _make_first_name,
        "last_name": _make_last_name,
        "email": _make_email,
        "phone": _make_phone,
        "address": _make_address,
        "street": _make_street,
        "company": _make_company,
        "city": _make_city,
        "state": _make_state,
        "zip": _make_zip,
        "city_state_zip": _make_city_state_zip,
        "apt": _make_apt,
        "initial": _make_initial,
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


def make_signature_image(width: int = 600, height: int = 200, seed: str = "sig") -> Image.Image:
    """Return a procedurally drawn transparent signature PNG.

    A sum of two sines with a small loop and an underline flourish reads as
    handwriting far better than joining random points, which looks like a
    seismograph.
    """
    import math

    r = random.Random(seed)
    W, H = max(120, int(width)), max(50, int(height))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    ink = (18, 22, 58, 228)

    n = 480
    x0, x1 = 0.05 * W, 0.95 * W
    base = 0.55 * H
    a1 = r.uniform(0.10, 0.18) * H
    a2 = r.uniform(0.04, 0.09) * H
    f1 = r.uniform(1.4, 2.2)
    f2 = r.uniform(3.0, 4.5)
    ph1, ph2 = r.uniform(0, 6.28), r.uniform(0, 6.28)
    slope = r.uniform(-0.05, 0.05) * H

    pts = []
    for i in range(n):
        t = i / (n - 1)
        x = x0 + (x1 - x0) * t
        y = base + a1 * math.sin(2 * math.pi * f1 * t + ph1) + a2 * math.sin(
            2 * math.pi * f2 * t + ph2
        ) + slope * t
        if 0.40 < t < 0.54:
            y += 0.16 * H * math.sin(2 * math.pi * (t - 0.40) / 0.14)
        pts.append((x, y))

    for i in range(1, len(pts)):
        w = 3 if i % 41 < 14 else 2
        draw.line([pts[i - 1], pts[i]], fill=ink, width=w)

    flourish = [
        (0.10 * W + (0.85 * W) * t, 0.86 * H + 0.035 * H * math.sin(2 * math.pi * 2.2 * t + ph1))
        for t in (j / 140 for j in range(141))
    ]
    for i in range(1, len(flourish)):
        draw.line([flourish[i - 1], flourish[i]], fill=(18, 22, 58, 185), width=2)

    return img


def seed_for(config_name: str, input_name: str, run_seed: int | str) -> str:
    """Deterministic document seed."""
    base = f"{config_name}:{input_name}:{run_seed}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()
