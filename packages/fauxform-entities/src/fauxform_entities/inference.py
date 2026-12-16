"""Advisory entity grouping for PII review.

The detector produces independent candidate spans.  This module proposes
which spans belong to the same person, organization or date so a reviewer can
accept them with one shared generator key.  It is intentionally conservative:
it uses form labels, page blocks and exact original values, and every
suggestion carries a confidence and human-readable reasons.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Iterable, Sequence

PERSON_TYPES = {
    "person",
    "first_name",
    "last_name",
    "middle_initial",
    "email",
    "phone",
    "address",
    "street",
    "city",
    "state",
    "zip",
    "city_state_zip",
    "apt",
    "ssn",
}
ORG_TYPES = {"company"}
DATE_TYPES = {"date"}
CONTACT_TYPES = {
    "email",
    "phone",
    "address",
    "street",
    "city",
    "state",
    "zip",
    "city_state_zip",
    "apt",
    "ssn",
}
PERSON_SECTIONS = {
    "employee",
    "preparer",
    "employer_rep",
    "signer",
    "spouse",
    "witness",
}
SECTION_LABELS = {
    "employee": "Employee",
    "preparer": "Preparer / translator",
    "employer_rep": "Employer representative",
    "employer_org": "Employer organization",
    "signer": "Signer",
    "spouse": "Spouse",
    "witness": "Witness",
    "organization": "Organization",
}
DATE_LABELS = {
    "dob": "Date of birth",
    "rehire_date": "Rehire date",
    "expiration_date": "Expiration date",
    "signature_date": "Signature date",
    "date": "Date",
}
DATE_KEYS = {
    "dob": "employee_dob",
    "rehire_date": "rehire_date",
    "expiration_date": "document_expiration",
    "signature_date": "signature_date",
    "date": "date",
}


@dataclass
class EntitySuggestion:
    """One proposed entity and the candidates that would share its key."""

    key: str
    label: str
    kind: str
    confidence: float
    reasons: list[str] = field(default_factory=list)
    members: list[dict[str, Any]] = field(default_factory=list)

    @property
    def pages(self) -> list[int]:
        return sorted(
            {
                int(member.get("page") or 0)
                for member in self.members
                if member.get("page")
            }
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "kind": self.kind,
            "confidence": round(float(self.confidence), 3),
            "reasons": list(self.reasons),
            "members": list(self.members),
            "pages": self.pages,
        }


@dataclass
class _Item:
    candidate: dict[str, Any]
    pii_type: str
    text: str
    label: str
    page: int
    page_type: str
    box: list[float]
    section: str
    kind: str
    role: str
    date_role: str | None = None

    @property
    def y0(self) -> float:
        return self.box[1]

    @property
    def y1(self) -> float:
        return self.box[3]

    @property
    def x0(self) -> float:
        return self.box[0]

    @property
    def height(self) -> float:
        return max(0.0, self.box[3] - self.box[1])


def _text(value: Any) -> str:
    return str(value or "").strip()


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def _box(candidate: dict[str, Any]) -> list[float]:
    for key in ("box_ref", "box_target", "box", "box_source"):
        value = candidate.get(key)
        if isinstance(value, (list, tuple)) and len(value) == 4:
            try:
                return [float(item) for item in value]
            except (TypeError, ValueError):
                continue
    return [0.0, 0.0, 0.0, 0.0]


def _section_for(label: str, page_type: str, pii_type: str) -> str:
    label_l = label.casefold()
    page_l = page_type.casefold()
    if "preparer" in label_l or "translator" in label_l or "preparer" in page_l:
        return "preparer"
    if any(
        token in label_l
        for token in (
            "employer",
            "authorized representative",
            "authorized rep",
            "name of employer",
        )
    ):
        if pii_type in {"company"} or any(
            token in label_l
            for token in ("business", "organization", "organization address")
        ):
            if pii_type in {"company", "address", "street", "city", "state", "zip", "city_state_zip"}:
                return "employer_org"
        return "employer_rep"
    if "rehire" in label_l:
        return "employee"
    if any(
        token in label_l
        for token in (
            "employee",
            "applicant",
            "holder",
            "taxpayer",
            "printed name",
            "signature of employee",
        )
    ):
        return "employee"
    if "employee" in page_l or "summary" in page_l:
        return "employee"
    if "reverification" in page_l:
        return "employee"
    if "signature" in page_l:
        return "signer"
    return ""


def _date_role(label: str, page_type: str) -> str:
    label_l = label.casefold()
    page_l = page_type.casefold()
    if "birth" in label_l:
        return "dob"
    if "rehire" in label_l:
        return "rehire_date"
    if "expiration" in label_l:
        return "expiration_date"
    if "today" in label_l or "signature" in label_l:
        return "signature_date"
    if "signature" in page_l:
        return "signature_date"
    return "date"


def _classify(candidate: dict[str, Any]) -> _Item | None:
    pii_type = _text(candidate.get("pii_type"))
    if not pii_type:
        return None
    label = _text(candidate.get("label"))
    page_type = _text(candidate.get("page_type"))
    box = _box(candidate)
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    try:
        page = int(candidate.get("page") or 0)
    except (TypeError, ValueError):
        page = 0
    text = _text(candidate.get("text"))
    section = _section_for(label, page_type, pii_type)
    if pii_type in ORG_TYPES:
        kind = "organization"
        role = "company"
    elif pii_type in DATE_TYPES:
        kind = "date"
        role = _date_role(label, page_type)
    elif pii_type in PERSON_TYPES:
        kind = "person"
        role = pii_type
    else:
        kind = "other"
        role = pii_type
    label_l = label.casefold()
    if kind == "person" and "other last" in label_l:
        role = "other_last"
    if kind == "person" and "signature" in label_l:
        candidate["field_kind"] = "region"
        candidate["generator_type"] = "signature_scribble"
    if pii_type == "address" and any(
        token in label_l
        for token in ("street number", "number and street", "number and name")
    ) and not any(token in label_l for token in ("business", "organization")):
        candidate["generator_type"] = "street"
    return _Item(
        candidate=candidate,
        pii_type=pii_type,
        text=text,
        label=label,
        page=page,
        page_type=page_type,
        box=box,
        section=section,
        kind=kind,
        role=role,
        date_role=role if kind == "date" else None,
    )


def _blocks(items: Sequence[_Item]) -> list[list[_Item]]:
    if not items:
        return []
    ordered = sorted(items, key=lambda item: (item.page, item.y0, item.x0))
    heights = [item.height for item in ordered if item.height > 0]
    line_height = median(heights) if heights else 12.0
    gap = max(120.0, 10.0 * line_height)
    blocks: list[list[_Item]] = []
    current: list[_Item] = []
    previous_page = None
    previous_bottom = 0.0
    for item in ordered:
        if previous_page is not None and item.page != previous_page:
            if current:
                blocks.append(current)
            current = []
            previous_bottom = 0.0
        if current and item.y0 - previous_bottom > gap:
            blocks.append(current)
            current = []
        current.append(item)
        previous_page = item.page
        previous_bottom = item.y1
    if current:
        blocks.append(current)
    return blocks


def _fill_missing_sections(block: Sequence[_Item]) -> None:
    known_person = {item.section for item in block if item.section in PERSON_SECTIONS}
    known_org = {item.section for item in block if item.section == "employer_org"}
    for item in block:
        if item.section:
            continue
        if item.kind in {"person", "other"} and item.role in PERSON_TYPES:
            if len(known_person) == 1:
                item.section = next(iter(known_person))
        elif item.kind == "other" and item.role in CONTACT_TYPES:
            if len(known_person) == 1:
                item.section = next(iter(known_person))
            elif known_org:
                item.section = "employer_org"
        elif item.kind == "organization":
            item.section = "employer_org" if known_org else "organization"


def _draft_person(section: str, items: Sequence[_Item]) -> EntitySuggestion | None:
    primary = [item for item in items if item.role != "other_last"]
    if not any(
        item.role in {"first_name", "last_name", "person", "middle_initial"}
        for item in primary
    ):
        return None
    members = [item.candidate for item in primary]
    for item in primary:
        item.candidate["entity_role"] = item.role
    return EntitySuggestion(
        key=section or "person",
        label=SECTION_LABELS.get(section, "Person"),
        kind="person",
        confidence=0.55,
        members=members,
    )


def _draft_alias(section: str, items: Sequence[_Item]) -> EntitySuggestion | None:
    alias = [item for item in items if item.role == "other_last"]
    if not alias:
        return None
    for item in alias:
        item.candidate["entity_role"] = "other_last"
    return EntitySuggestion(
        key=f"{section or 'person'}_other_last",
        label="Other last name",
        kind="person",
        confidence=0.55,
        members=[item.candidate for item in alias],
    )


def _draft_org(section: str, items: Sequence[_Item]) -> EntitySuggestion | None:
    company = [item for item in items if item.kind == "organization"]
    if not company:
        return None
    members = [item.candidate for item in items]
    for item in items:
        item.candidate["entity_role"] = item.role
    has_address = any(
        item.role in {"address", "street", "city", "state", "zip", "city_state_zip"}
        for item in items
    )
    confidence = 0.75 if has_address else 0.55
    reasons = ["organization name and address grouped"] if has_address else []
    return EntitySuggestion(
        key=section or "organization",
        label=SECTION_LABELS.get(section, "Organization"),
        kind="organization",
        confidence=confidence,
        reasons=reasons,
        members=members,
    )


def _draft_dates(items: Sequence[_Item]) -> list[EntitySuggestion]:
    drafts: list[EntitySuggestion] = []
    seen: dict[str, EntitySuggestion] = {}
    for item in items:
        key = _norm(item.text)
        if not key:
            continue
        draft = seen.get(key)
        if draft is None:
            role = item.date_role or "date"
            draft = EntitySuggestion(
                key=role,
                label=DATE_LABELS.get(role, "Date"),
                kind="date",
                confidence=0.7 if role != "date" else 0.55,
                reasons=(
                    ["form label identifies the date role"] if role != "date" else []
                ),
                members=[],
            )
            seen[key] = draft
            drafts.append(draft)
        item.candidate["entity_role"] = item.date_role or "date"
        draft.members.append(item.candidate)
    return drafts


def _draft_block(block: Sequence[_Item]) -> list[EntitySuggestion]:
    _fill_missing_sections(block)
    drafts: list[EntitySuggestion] = []
    sections = sorted({item.section for item in block if item.section})
    for section in sections:
        section_items = [item for item in block if item.section == section]
        if section == "employer_org" or any(
            item.kind == "organization" for item in section_items
        ):
            org = _draft_org(section, section_items)
            if org is not None:
                drafts.append(org)
                section_items = [
                    item for item in section_items if item.kind != "organization"
                ]
        person_items = [
            item
            for item in section_items
            if item.kind == "person"
            or (item.kind == "other" and item.role in CONTACT_TYPES)
        ]
        if person_items:
            person = _draft_person(section, person_items)
            if person is not None:
                drafts.append(person)
            alias = _draft_alias(section, person_items)
            if alias is not None:
                drafts.append(alias)
    unattached = [item for item in block if not item.section]
    if unattached:
        person_items = [
            item
            for item in unattached
            if item.kind == "person"
            or (item.kind == "other" and item.role in CONTACT_TYPES)
        ]
        if person_items:
            person = _draft_person("", person_items)
            if person is not None:
                drafts.append(person)
            alias = _draft_alias("", person_items)
            if alias is not None:
                drafts.append(alias)
        org = _draft_org("organization", [item for item in unattached if item.kind == "organization"])
        if org is not None:
            drafts.append(org)
    drafts.extend(_draft_dates([item for item in block if item.kind == "date"]))
    return drafts


def _person_name(draft: EntitySuggestion) -> tuple[str, str]:
    first = ""
    last = ""
    full = ""
    for member in draft.members:
        role = _text(member.get("entity_role"))
        text = _text(member.get("text"))
        if role == "first_name" and not first:
            first = _norm(text)
        elif role == "last_name" and not last:
            last = _norm(text)
        elif role == "person" and not full:
            full = _norm(text.split(",", 1)[0])
    if first and last:
        return first, last
    if full:
        parts = full.split()
        if len(parts) >= 2:
            return parts[0], parts[-1]
        return full, ""
    return first, last


def _draft_contacts(draft: EntitySuggestion) -> set[str]:
    contacts: set[str] = set()
    for member in draft.members:
        role = _text(member.get("entity_role"))
        if role in {"email", "phone", "ssn"}:
            value = _norm(_text(member.get("text")))
            if value:
                contacts.add(f"{role}:{value}")
    return contacts


def _edit_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, start=1):
        current = [left_index]
        for right_index, right_char in enumerate(right, start=1):
            current.append(
                min(
                    previous[right_index] + 1,
                    current[right_index - 1] + 1,
                    previous[right_index - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return 1.0 - _edit_distance(left, right) / max(len(left), len(right))


def _compatible_roles(left: str, right: str) -> bool:
    return left == right or not left or not right


def _fuzzy_name_score(
    left: tuple[str, str],
    right: tuple[str, str],
    threshold: float,
) -> float | None:
    if not all(left) or not all(right):
        return None
    first = _similarity(left[0], right[0])
    last = _similarity(left[1], right[1])
    if first < threshold or last < threshold:
        return None
    return (first + last) / 2.0


def _merge_into(target: EntitySuggestion, source: EntitySuggestion) -> None:
    existing = {id(member) for member in target.members}
    for member in source.members:
        if id(member) not in existing:
            target.members.append(member)
    target.confidence = max(target.confidence, source.confidence)
    for reason in source.reasons:
        if reason not in target.reasons:
            target.reasons.append(reason)


def _merge_people(
    drafts: Sequence[EntitySuggestion],
    threshold: float,
) -> list[EntitySuggestion]:
    merged: list[EntitySuggestion] = []
    for draft in drafts:
        identity = _person_name(draft)
        contacts = _draft_contacts(draft)
        match: EntitySuggestion | None = None
        reason = "same first/last name across pages"
        boost = 0.15
        fuzzy_score = 0.0
        for existing in merged:
            existing_identity = _person_name(existing)
            existing_contacts = _draft_contacts(existing)
            if identity[0] and identity == existing_identity:
                match = existing
                fuzzy_score = 0.0
                break
            if contacts and contacts & existing_contacts:
                match = existing
                reason = "same contact value across pages"
                fuzzy_score = 0.0
                break
            if _compatible_roles(draft.key, existing.key):
                score = _fuzzy_name_score(identity, existing_identity, threshold)
                if score is not None and score > fuzzy_score:
                    fuzzy_score = score
                    match = existing
        if match is not None and fuzzy_score:
            reason = f"fuzzy name match across pages ({fuzzy_score:.2f})"
            boost = 0.1
        if match is None:
            merged.append(draft)
            continue
        _merge_into(match, draft)
        if match.confidence < 0.9:
            match.confidence = min(0.98, match.confidence + boost)
        if reason not in match.reasons:
            match.reasons.append(reason)
    return merged


def _org_identity(draft: EntitySuggestion) -> set[str]:
    values: set[str] = set()
    for member in draft.members:
        role = _text(member.get("entity_role"))
        text = _norm(_text(member.get("text")))
        if text and role in {"company", "address", "city_state_zip"}:
            values.add(f"{role}:{text}")
    return values


def _org_value(draft: EntitySuggestion, roles: set[str]) -> str:
    for member in draft.members:
        role = _text(member.get("entity_role"))
        if role in roles:
            value = _norm(_text(member.get("text")))
            if value:
                return value
    return ""


def _merge_orgs(
    drafts: Sequence[EntitySuggestion],
    threshold: float,
) -> list[EntitySuggestion]:
    merged: list[EntitySuggestion] = []
    for draft in drafts:
        identity = _org_identity(draft)
        match: EntitySuggestion | None = None
        reason = "same organization value across pages"
        boost = 0.15
        score = 0.0
        for existing in merged:
            if identity & _org_identity(existing):
                match = existing
                score = 0.0
                break
            if not _compatible_roles(draft.key, existing.key):
                continue
            company = _org_value(draft, {"company"})
            existing_company = _org_value(existing, {"company"})
            if company and existing_company:
                candidate_score = _similarity(company, existing_company)
                if candidate_score >= threshold and candidate_score > score:
                    match = existing
                    score = candidate_score
        if match is None:
            merged.append(draft)
            continue
        if score:
            reason = f"fuzzy organization match across pages ({score:.2f})"
            boost = 0.1
        _merge_into(match, draft)
        if match.confidence < 0.9:
            match.confidence = min(0.98, match.confidence + boost)
        if reason not in match.reasons:
            match.reasons.append(reason)
    return merged


def _merge_dates(drafts: Sequence[EntitySuggestion]) -> list[EntitySuggestion]:
    merged: list[EntitySuggestion] = []
    for draft in drafts:
        value = next(
            (_norm(_text(member.get("text"))) for member in draft.members if _text(member.get("text"))),
            "",
        )
        match = None
        for existing in merged:
            existing_value = next(
                (
                    _norm(_text(member.get("text")))
                    for member in existing.members
                    if _text(member.get("text"))
                ),
                "",
            )
            if value and value == existing_value:
                match = existing
                break
        if match is None:
            merged.append(draft)
            continue
        _merge_into(match, draft)
        if match.confidence < 0.9:
            match.confidence = min(0.98, match.confidence + 0.2)
        if "same original date across pages" not in match.reasons:
            match.reasons.append("same original date across pages")
    return merged


def _unique_key(base: str, used: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", base.casefold()).strip("_") or "entity"
    if slug not in used:
        used.add(slug)
        return slug
    index = 2
    while f"{slug}_{index}" in used:
        index += 1
    value = f"{slug}_{index}"
    used.add(value)
    return value


def _finalize(
    draft: EntitySuggestion,
    used_keys: set[str],
) -> EntitySuggestion:
    pages = {int(member.get("page") or 0) for member in draft.members}
    has_name = any(
        _text(member.get("entity_role")) in {"first_name", "last_name", "person"}
        for member in draft.members
    )
    if has_name:
        draft.confidence = min(0.98, draft.confidence + 0.15)
        draft.reasons.append("name fields grouped together")
    if len(pages) > 1:
        draft.confidence = min(0.98, draft.confidence + 0.1)
        if not any("across pages" in reason for reason in draft.reasons):
            draft.reasons.append("fields span multiple pages")
    if draft.kind != "date" and draft.reasons:
        draft.confidence = min(0.98, draft.confidence + 0.05)
    if draft.kind == "date":
        base = DATE_KEYS.get(draft.key, draft.key)
    elif draft.kind == "organization":
        base = "employer_org" if draft.key in {"employer_org", "organization"} else draft.key
    else:
        base = draft.key
    draft.key = _unique_key(base, used_keys)
    for member in draft.members:
        member["entity_key"] = draft.key
        member["entity_label"] = draft.label
        member["entity_kind"] = draft.kind
        member["entity_confidence"] = round(float(draft.confidence), 3)
        member["entity_reasons"] = list(draft.reasons)
    draft.members.sort(
        key=lambda member: (
            int(member.get("page") or 0),
            _box(member)[1],
            _box(member)[0],
        )
    )
    return draft


def infer_entities(
    candidates: Iterable[dict[str, Any]],
    *,
    existing_keys: Iterable[str] = (),
    threshold: float = 0.8,
) -> list[EntitySuggestion]:
    """Return advisory entity suggestions and annotate ``candidates``.

    ``candidates`` are mutable candidate mappings (the same shape written to
    ``pii_queue.jsonl``).  Each grouped candidate receives ``entity_key``,
    ``entity_label``, ``entity_kind``, ``entity_role``, ``entity_confidence``
    and ``entity_reasons``.  Nothing is applied to a config automatically.
    """
    match_threshold = float(threshold)
    if not 0.0 <= match_threshold <= 1.0:
        raise ValueError(
            f"entity match threshold must be between 0 and 1, got {threshold!r}"
        )
    candidate_list = list(candidates)
    items = [item for item in (_classify(candidate) for candidate in candidate_list) if item]
    drafts: list[EntitySuggestion] = []
    for block in _blocks(items):
        drafts.extend(_draft_block(block))

    people = _merge_people(
        [draft for draft in drafts if draft.kind == "person"],
        match_threshold,
    )
    orgs = _merge_orgs(
        [draft for draft in drafts if draft.kind == "organization"],
        match_threshold,
    )
    dates = _merge_dates([draft for draft in drafts if draft.kind == "date"])
    existing = {str(key).strip() for key in existing_keys if str(key).strip()}
    # Existing keys are intentionally reusable: in a config that already has
    # employee fields, the useful suggestion is ``employee``, not
    # ``employee_2``.  The reviewer can still rename it.
    used_keys: set[str] = set()
    finalized = [
        _finalize(draft, used_keys) for draft in [*people, *orgs, *dates]
    ]
    for draft in finalized:
        if draft.key in existing and "matches an existing entity key" not in draft.reasons:
            draft.reasons.append("matches an existing entity key")
            for member in draft.members:
                member["entity_reasons"] = list(draft.reasons)
    finalized.sort(key=lambda draft: (draft.kind, draft.key))
    return finalized


__all__ = ["EntitySuggestion", "infer_entities"]
