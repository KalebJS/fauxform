"""Runtime parse plans: dynamic region redaction and fallback fields.

The parse policy is keyed by page type in the config.  A recognized page with
a policy gets one runtime ``region`` field built here; an unrecognized page is
handled by the global fallback policy.  Nothing in this module writes YAML.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pymupdf

from formmask_core import Config, FieldConfig, ParsePolicy, StageError
from formmask_masking import ResolvedField, resolve_field_box

if TYPE_CHECKING:  # pragma: no cover - typing only
    from formmask_pipeline.prepare import PreparedPage

FALLBACK_PAGE_TYPE = "_fallback"
"""Reserved page type for ephemeral fallback fields; never written to config."""

_MIN_OVERLAP_AREA = 0.5
"""Ignore sub-point overlaps caused by rounding, not a real field collision."""


@dataclass
class ParsePlan:
    """Per-target-page decision produced by the parse policy."""

    page_type: str | None
    action: str
    redaction_style: str
    region_ref: list[float] | None
    region_target: list[float] | None = None
    fallback: bool = False
    escalated: bool = False
    escalation_reason: str | None = None
    detections: int = 0
    review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "dynamic",
            "action": self.action,
            "redaction_style": self.redaction_style,
            "fallback": self.fallback,
            "escalated": self.escalated,
            "escalation_reason": self.escalation_reason,
            "detections": self.detections,
            "review_required": self.review_required,
        }


def plan_for_page(config: Config, prepared: PreparedPage) -> ParsePlan | None:
    """Return the parse plan for a recognized policy page or fallback page."""
    page_type = prepared.match.page_type
    if page_type is not None:
        policy = config.parse_policy(page_type)
        if policy is None:
            return None
        return ParsePlan(
            page_type=page_type,
            action=policy.action,
            redaction_style=policy.redaction_style,
            region_ref=list(policy.region) if policy.region is not None else None,
            review_required=policy.action != "redact_all",
        )

    fallback = config.parse_fallback
    if fallback.mode != "dynamic":
        return None
    return ParsePlan(
        page_type=None,
        action=fallback.action,
        redaction_style=fallback.redaction_style,
        region_ref=list(fallback.region) if fallback.region is not None else None,
        fallback=True,
        review_required=True,
    )


def apply_dynamic_parse(
    config: Config,
    prepared_pages: list[PreparedPage],
    *,
    target_doc: pymupdf.Document | None = None,
    reference_doc: pymupdf.Document | None = None,
) -> list[str]:
    """Attach runtime region fields for every policy or fallback page.

    Must run after ``prepare_page`` (registration/static fields are final) and
    before ``mask_prepared_pages``.  ``target_doc`` and ``reference_doc`` are
    optional for callers that only need mapping validation; the document
    pipeline passes both so mapped regions can be checked against mapped
    static field boxes.
    """
    warnings: list[str] = []
    validated: set[str] = set()

    for prepared in prepared_pages:
        plan = prepared.parse
        if plan is None:
            continue
        if any(item.field.source == "runtime_parse" for item in prepared.fields):
            continue

        if plan.action == "redact_detected":
            raise StageError(
                f"page {prepared.page}: parse action 'redact_detected' is not "
                "implemented yet; use 'redact_all'"
            )
        if plan.action != "redact_all":
            raise StageError(
                f"page {prepared.page}: unsupported parse action {plan.action!r}"
            )

        target_page = _target_page(target_doc, prepared.page)
        policy: ParsePolicy | None = None
        reference_page: pymupdf.Page | None = None
        reference_rect: list[float] | None = None
        if not plan.fallback:
            page_type = prepared.match.page_type
            policy = config.parse_policy(page_type)
            if policy is None:
                continue
            template = config.page_template(page_type or "")
            if (
                reference_doc is not None
                and template is not None
                and 1 <= template.reference_page <= reference_doc.page_count
            ):
                reference_page = reference_doc[template.reference_page - 1]
                reference_rect = [
                    0.0,
                    0.0,
                    float(reference_page.rect.width),
                    float(reference_page.rect.height),
                ]
            if policy.page_type not in validated:
                validate_region_against_fields(config, reference_page, policy)
                validated.add(policy.page_type)
            if policy.region is not None:
                if prepared.registration is None:
                    raise StageError(
                        f"page {prepared.page}: the {policy.page_type!r} parse "
                        "region requires registration, but the page has none"
                    )
                if prepared.registration.warning:
                    raise StageError(
                        f"page {prepared.page}: cannot map the "
                        f"{policy.page_type!r} parse region because registration "
                        f"quality is insufficient ({prepared.registration.warning})"
                    )

        box_ref, box_target, box_source = region_box_for_page(
            config=config,
            prepared=prepared,
            region=policy.region if policy is not None else plan.region_ref,
            target_page=target_page,
            reference_rect=reference_rect,
            fallback=plan.fallback,
        )
        _validate_mapped_overlap(
            prepared,
            box_target,
            policy.page_type if policy is not None else None,
        )
        prepared.fields.append(
            build_redact_all_field(
                prepared=prepared,
                plan=plan,
                box_ref=box_ref,
                box_target=box_target,
                box_source=box_source,
            )
        )
        plan.region_target = list(box_target)
        if plan.fallback:
            message = (
                f"page {prepared.page}: page type could not be determined; the "
                f"dynamic fallback redacted the page ({plan.redaction_style}) "
                "and requires review"
            )
            prepared.warnings.append(message)
            warnings.append(message)

    return warnings


def build_redact_all_field(
    *,
    prepared: PreparedPage,
    plan: ParsePlan,
    box_ref: list[float],
    box_target: list[float],
    box_source: list[float],
) -> ResolvedField:
    """Build the ephemeral ``runtime_parse`` region field for one page."""
    page_type = prepared.match.page_type
    field_page_type = page_type or FALLBACK_PAGE_TYPE
    name = (
        f"fallback_redaction_p{prepared.page}"
        if plan.fallback
        else f"{field_page_type}_redaction_p{prepared.page}"
    )
    field = FieldConfig(
        name=name,
        page=prepared.page,
        kind="region",
        page_type=field_page_type,
        box=list(box_ref),
        generator={"type": "blank"},
        erase_graphics="touched",
        redaction_style=plan.redaction_style,
        source="runtime_parse",
        page_explicit=True,
    )
    return ResolvedField(
        field=field,
        box=list(box_target),
        page_type=page_type,
        reference_page=prepared.reference_page,
        box_source=list(box_source),
    )


def validate_region_against_fields(
    config: Config,
    reference_page: pymupdf.Page | None,
    policy: ParsePolicy,
) -> None:
    """Fail closed when a static field would sit under the dynamic bar.

    The check uses reference-page points and runs once per page type per run.
    A whole-page region (``region`` omitted) is only valid for a page type with
    no static fields.
    """
    fields = config.fields_for_page_type(policy.page_type)
    if policy.region is None:
        if fields:
            names = ", ".join(field.name for field in fields)
            raise StageError(
                f"page type {policy.page_type!r} has a whole-page dynamic region "
                f"but also static field(s) {names}; configure "
                f"parse.pages[{policy.page_type!r}].region outside those fields"
            )
        return

    region = list(policy.region)
    if reference_page is not None:
        width = float(reference_page.rect.width)
        height = float(reference_page.rect.height)
        x0, y0, x1, y1 = region
        if x0 < -1.0 or y0 < -1.0 or x1 > width + 1.0 or y1 > height + 1.0:
            raise StageError(
                f"parse.pages[{policy.page_type!r}].region {region} is outside "
                f"the reference page ({width:.1f} x {height:.1f})"
            )

    overlapping = [
        field.name
        for field in fields
        if _overlap_area(field.box, region) > _MIN_OVERLAP_AREA
    ]
    if overlapping:
        raise StageError(
            f"static field(s) {', '.join(overlapping)} intersect the "
            f"{policy.page_type!r} dynamic parse region {region}"
        )


def region_box_for_page(
    *,
    config: Config,
    prepared: PreparedPage,
    region: list[float] | None,
    target_page: pymupdf.Page | None,
    reference_rect: list[float] | None,
    fallback: bool,
) -> tuple[list[float], list[float], list[float]]:
    """Return ``(box_ref, box_target, box_source)`` for a region field.

    A configured region is in reference-page points for a recognized page, so
    it is mapped through registration.  For a fallback page it is in the
    normalized target frame, and all three boxes are the target box.  An
    omitted region always means the whole normalized target page, which needs
    no registration mapping.
    """
    width, height = _normalized_size(prepared, target_page)
    if region is None:
        box_target = [0.0, 0.0, width, height]
        box_source = _unmap_box(prepared, box_target)
        box_ref = (
            list(reference_rect)
            if reference_rect is not None and not fallback
            else list(box_target)
        )
        return box_ref, box_target, box_source

    if fallback:
        box_target = [float(value) for value in region]
        box_source = _unmap_box(prepared, box_target)
        return list(box_target), box_target, box_source

    if prepared.registration is None or target_page is None:
        raise StageError(
            f"page {prepared.page}: cannot map the configured parse region "
            "without registration and a target page"
        )
    mapping_field = FieldConfig(
        name=f"{prepared.match.page_type}_parse_region_p{prepared.page}",
        page=prepared.page,
        kind="region",
        page_type=prepared.match.page_type or FALLBACK_PAGE_TYPE,
        box=[float(value) for value in region],
        generator={"type": "blank"},
        erase_graphics="touched",
        redaction_style="bar",
        source="runtime_parse",
        page_explicit=True,
    )
    mapped, _score, warning = resolve_field_box(
        mapping_field,
        target_page,
        config,
        prepared.registration,
        Path("."),
    )
    if warning:
        raise StageError(
            f"page {prepared.page}: could not map the "
            f"{prepared.match.page_type!r} parse region: {warning}"
        )
    if mapped is None or len(mapped) != 4:
        raise StageError(
            f"page {prepared.page}: the {prepared.match.page_type!r} parse "
            "region could not be resolved on the target page"
        )
    box_target = [float(value) for value in mapped]
    box_source = _unmap_box(prepared, box_target)
    return [float(value) for value in region], box_target, box_source


def _target_page(
    target_doc: pymupdf.Document | None,
    page_number: int,
) -> pymupdf.Page | None:
    if target_doc is None or page_number < 1 or page_number > target_doc.page_count:
        return None
    return target_doc[page_number - 1]


def _normalized_size(prepared: PreparedPage, target_page: pymupdf.Page | None) -> tuple[float, float]:
    width = prepared.transform.normalized_width
    height = prepared.transform.normalized_height
    if width is None or height is None:
        if target_page is None:
            raise StageError(
                f"page {prepared.page}: cannot determine the parse region page size"
            )
        width = float(target_page.rect.width)
        height = float(target_page.rect.height)
    if width <= 0 or height <= 0:
        raise StageError(
            f"page {prepared.page}: invalid parse region page size "
            f"{width:.1f} x {height:.1f}"
        )
    return float(width), float(height)


def _unmap_box(prepared: PreparedPage, box: list[float]) -> list[float]:
    return [float(value) for value in prepared.transform.unmap_box(box)]


def _validate_mapped_overlap(
    prepared: PreparedPage,
    region_target: list[float],
    page_type: str | None,
) -> None:
    """Catch a mapped region that would cover a mapped static field."""
    for resolved in prepared.fields:
        if resolved.status or resolved.field.source == "runtime_parse":
            continue
        if len(resolved.box) != 4:
            continue
        if _overlap_area(resolved.box, region_target) > _MIN_OVERLAP_AREA:
            label = page_type or "fallback"
            raise StageError(
                f"page {prepared.page}: static field {resolved.field.name} "
                f"intersects the {label!r} dynamic parse region after registration"
            )


def _overlap_area(first: list[float], second: list[float]) -> float:
    """Return the intersection area of two ``[x0, y0, x1, y1]`` boxes."""
    if len(first) != 4 or len(second) != 4:
        return 0.0
    x0 = max(float(first[0]), float(second[0]))
    y0 = max(float(first[1]), float(second[1]))
    x1 = min(float(first[2]), float(second[2]))
    y1 = min(float(first[3]), float(second[3]))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


__all__ = [
    "FALLBACK_PAGE_TYPE",
    "ParsePlan",
    "apply_dynamic_parse",
    "build_redact_all_field",
    "plan_for_page",
    "region_box_for_page",
    "validate_region_against_fields",
]
