"""Turn accepted PII candidates into config fields."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable, Sequence

from formmask_core.config import Config, load_config, save_config
from formmask_core.schemas import PiiCandidate
from formmask_pii.mapping import generator_for_pii_type

_CANDIDATE_KEYS = {
    "page",
    "text",
    "pii_type",
    "confidence",
    "box",
    "page_type",
    "source",
    "box_target",
    "box_source",
    "box_ref",
    "scan_source",
    "label",
    "entity_key",
    "entity_label",
    "entity_kind",
    "entity_role",
    "entity_confidence",
    "entity_reasons",
    "field_kind",
    "generator_type",
}


def _as_candidate(value: PiiCandidate | dict[str, Any]) -> PiiCandidate:
    if isinstance(value, PiiCandidate):
        return value
    if not isinstance(value, dict):
        raise ValueError("candidates must be PiiCandidate objects or mappings")
    payload = {key: value[key] for key in _CANDIDATE_KEYS if key in value}
    return PiiCandidate(**payload)


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return slug or "pii_field"


def _unique_name(base: str, used: set[str]) -> str:
    name = base
    index = 2
    while name in used:
        name = f"{base}_{index}"
        index += 1
    used.add(name)
    return name


def candidate_to_field(
    candidate: PiiCandidate,
    *,
    name: str,
    config: Config,
) -> dict[str, Any]:
    """Build one YAML field row from a candidate.

    ``box_ref`` must be populated.  It is produced by running the PII stage
    with a config so the target page can be registered to its reference page.
    Target-scan rows pin ``page`` so the field applies to the detected page
    only; reference-page scans fan out by ``page_type`` instead.
    """
    box = [float(value) for value in candidate.box_ref]
    if len(box) != 4:
        raise ValueError(
            f"candidate {candidate.text!r} has no reference-page box; "
            "run PII detection with --config against a registerable page"
        )
    if candidate.generator_type:
        generator = {"type": candidate.generator_type}
    else:
        generator = generator_for_pii_type(candidate.pii_type)
    entity_key = str(candidate.entity_key or "").strip()
    if entity_key:
        generator["key"] = entity_key
    kind = candidate.field_kind or "text"
    row: dict[str, Any] = {
        "name": name,
        "kind": kind,
        "box": box,
        "generator": generator,
        "source": "auto_pii",
        "pii_type": candidate.pii_type,
        "confidence": float(candidate.confidence),
    }
    if kind == "region":
        row["erase_graphics"] = "bands"
    if candidate.page_type is None:
        raise ValueError(
            "a recognized page_type is required before a PII candidate can "
            "become a field"
        )
    if config.page_template(candidate.page_type) is None:
        raise ValueError(
            f"candidate page_type {candidate.page_type!r} is not in the config"
        )
    row["page_type"] = candidate.page_type
    # A candidate scanned directly from the reference page is already in
    # reference coordinates and has no target page.  Omit ``page`` so the
    # field fans out to every page of this type instead of pinning the
    # reference page number.  Target-document scans keep the exact page.
    if candidate.scan_source != "reference" and candidate.page:
        row["page"] = int(candidate.page)
    return row


def _same_box(first: Sequence[float], second: Sequence[float], tolerance: float = 2.0) -> bool:
    if len(first) != 4 or len(second) != 4:
        return False
    return all(abs(float(a) - float(b)) <= tolerance for a, b in zip(first, second))


def _is_duplicate(
    row: dict[str, Any],
    existing: Sequence[dict[str, Any]],
) -> bool:
    for field in existing:
        if str(field.get("pii_type")) != str(row.get("pii_type")):
            continue
        if str(field.get("source")) != str(row.get("source")):
            continue
        if str(field.get("page_type")) != str(row.get("page_type")):
            continue
        # A field without an explicit page covers every page of its type,
        # so it already includes a pinned candidate.  Two pinned fields
        # only collide on the same target page.
        field_page = field.get("page")
        row_page = row.get("page")
        if field_page is not None and row_page is not None:
            if int(field_page) != int(row_page):
                continue
        if _same_box(field.get("box", []), row.get("box", [])):
            return True
    return False


def accept_candidates(
    config_path: Path | str,
    candidates: Iterable[PiiCandidate | dict[str, Any]],
    *,
    names: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Append accepted candidates to a config and save it atomically.

    Returns ``(accepted_rows, skipped_rows)``.  Existing fields are matched by
    PII type, route and reference box so re-accepting the same candidate is a
    no-op instead of a duplicate.  The route includes the pinned target page,
    so equal values on different pages are accepted separately.
    """
    path = Path(config_path)
    config = load_config(path)
    raw = dict(config.raw)
    raw_fields = list(raw.get("fields") or [])

    used_names = {
        str(row.get("name"))
        for row in raw_fields
        if isinstance(row, dict) and row.get("name")
    }
    existing = [
        {
            "pii_type": field.pii_type,
            "source": field.source,
            "page_type": field.page_type,
            "page": field.page if field.page_explicit else None,
            "box": field.box,
        }
        for field in config.fields
    ]

    accepted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    provided_names = list(names or [])
    for index, value in enumerate(candidates):
        candidate = _as_candidate(value)
        if provided_names and index < len(provided_names):
            name = _unique_name(_slug(provided_names[index]), used_names)
        elif candidate.entity_key:
            if candidate.generator_type == "signature_scribble":
                role = "signature"
            else:
                role = (
                    candidate.entity_role
                    or candidate.generator_type
                    or candidate.pii_type
                )
            name = _unique_name(
                _slug(f"{candidate.entity_key}_{role}"),
                used_names,
            )
        else:
            name = _unique_name(_slug(f"pii_{candidate.pii_type}"), used_names)
        row = candidate_to_field(candidate, name=name, config=config)
        if _is_duplicate(row, existing):
            skipped.append(row)
            continue
        existing.append(row)
        raw_fields.append(row)
        accepted.append(row)

    if not accepted:
        return accepted, skipped

    raw["fields"] = raw_fields
    tmp = path.parent / f".formmask-{path.name}.tmp"
    try:
        save_config(tmp, raw)
        load_config(tmp)
        tmp.replace(path)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return accepted, skipped


__all__ = ["accept_candidates", "candidate_to_field"]
