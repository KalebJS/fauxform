"""Per-page recognition, registration and field resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import pymupdf

from formmask_core import (
    Config,
    FieldConfig,
    PageMatch,
    PageTransform,
    StageError,
)
from formmask_masking import ResolvedField, resolve_field_box
from formmask_pages import recognize_page
from formmask_pipeline.observe import (
    ObservedPage,
    normalized_target_image,
    observe_page,
)
from formmask_pipeline.routing import fields_for_target_page, page_templates
from formmask_preprocess import PreprocessResult, preprocess_page
from formmask_registration import Registration, register_reference_to_target


@dataclass
class PreparedPage:
    """Recognition, registration and field boxes for one target page."""

    page: int
    match: PageMatch
    transform: PageTransform
    status: str = "unrecognized"
    reference_page: int | None = None
    registration: Registration | None = None
    fields: list[ResolvedField] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text_excerpt: str = ""
    deskew: dict[str, Any] | None = None


def _registration_dict(registration: Registration | None) -> dict[str, Any] | None:
    if registration is None:
        return None
    return registration.to_dict()


def _fields_outside_page(
    preprocess: PreprocessResult,
    fields: list[ResolvedField],
) -> list[str]:
    width = preprocess.transform.normalized_width
    height = preprocess.transform.normalized_height
    if width is None or height is None:
        return []
    names = []
    for resolved in fields:
        if resolved.status or len(resolved.box) != 4:
            continue
        x0, y0, x1, y1 = resolved.box
        if x0 < -1.0 or y0 < -1.0 or x1 > width + 1.0 or y1 > height + 1.0:
            names.append(resolved.field.name)
    return names


def _register_and_resolve(
    config: Config,
    reference_page: pymupdf.Page,
    target_page: pymupdf.Page,
    page_number: int,
    config_dir: Path,
    preprocess: PreprocessResult,
    fields: list[FieldConfig],
    page_type: str,
    reference_number: int,
) -> tuple[Registration, list[ResolvedField], list[str]]:
    target_image = normalized_target_image(target_page, preprocess, config.reference_dpi)
    registration = register_reference_to_target(
        reference_page,
        target_page,
        config.reference_dpi,
        tgt_image=target_image,
    )
    warnings: list[str] = []
    if registration.warning:
        warnings.append(registration.warning)
    resolved: list[ResolvedField] = []
    for field_config in fields:
        box, score, warning = resolve_field_box(
            field_config,
            target_page,
            config,
            registration,
            config_dir,
            tgt_image=target_image,
        )
        if warning:
            warnings.append(warning)
        if box is None:
            status = "anchor-missing" if field_config.anchor is not None else "not-located"
            warnings.append(f"could not locate field {field_config.name}")
            resolved.append(
                ResolvedField(
                    field=field_config,
                    box=[],
                    anchor_score=score,
                    page_type=page_type,
                    reference_page=reference_number,
                    status=status,
                )
            )
            continue
        resolved.append(
            ResolvedField(
                field=field_config,
                box=box,
                anchor_score=score,
                page_type=page_type,
                reference_page=reference_number,
                box_source=preprocess.transform.unmap_box(box),
            )
        )
    return registration, resolved, warnings


def prepare_page(
    config: Config,
    reference_doc: pymupdf.Document,
    target_page: pymupdf.Page,
    page_number: int,
    config_dir: Path,
    page_type_override: str | None = None,
    observed: ObservedPage | None = None,
    match: PageMatch | None = None,
) -> PreparedPage:
    """Recognize, register and locate fields for one target page.

    ``DocumentPipeline`` passes a precomputed observation and document-level
    match.  Single-page callers (stage mask, doctor) omit them and fall back to
    per-page observation/recognition.
    """
    templates = page_templates(config)
    if observed is None:
        observed = observe_page(config, target_page, page_number)
    preprocess = observed.preprocess

    if page_type_override is not None:
        if config.page_template(page_type_override) is None:
            raise StageError(f"unknown page type {page_type_override!r}")
        match = PageMatch(
            page=page_number,
            page_type=page_type_override,
            confidence=1.0,
            method="override",
            candidates=[
                {
                    "page_type": page_type_override,
                    "confidence": 1.0,
                    "method": "override",
                }
            ],
        )
    elif match is None:
        mapped = config.recognition.page_map.get(page_number)
        if mapped is not None:
            if config.page_template(mapped) is None:
                raise StageError(f"unknown page type {mapped!r} in page_map")
            match = PageMatch(
                page=page_number,
                page_type=mapped,
                confidence=1.0,
                method="override",
                candidates=[
                    {"page_type": mapped, "confidence": 1.0, "method": "override"}
                ],
            )
        else:
            match = recognize_page(
                page_number,
                observed.text,
                templates,
                config.recognition,
                label=observed.label,
                bookmark=observed.bookmark,
            )
    else:
        match.page = page_number
    match.text_source = observed.text_source
    match.ocr_engine = observed.ocr_engine

    prepared = PreparedPage(
        page=page_number,
        match=match,
        transform=preprocess.transform,
        warnings=list(observed.warnings) + list(match.warnings),
        text_excerpt=observed.text.strip()[:240],
        deskew=preprocess.deskew.to_manifest(page_number) if preprocess.raster else None,
    )

    if match.page_type is None:
        prepared.status = "unrecognized"
        prepared.warnings.append(
            f"page {page_number}: page type could not be determined; add a text "
            "rule, bookmark/page label, sequence entry or page_map override"
        )
        return prepared

    template = config.page_template(match.page_type)
    if template is None:
        prepared.status = "unrecognized"
        prepared.warnings.append(
            f"page {page_number}: page type {match.page_type!r} has no reference page"
        )
        return prepared

    if template.reference_page < 1 or template.reference_page > reference_doc.page_count:
        raise StageError(
            f"page type {match.page_type!r} references page {template.reference_page}, "
            f"but the reference PDF has {reference_doc.page_count} page(s)"
        )

    prepared.reference_page = template.reference_page
    reference_page = reference_doc[template.reference_page - 1]
    fields = fields_for_target_page(config, page_number, match.page_type)
    # Register every recognized page, even when it has no configured fields:
    # PII discovery and previews need the reference mapping too.
    registration, resolved, field_warnings = _register_and_resolve(
        config,
        reference_page,
        target_page,
        page_number,
        config_dir,
        preprocess,
        fields,
        match.page_type,
        template.reference_page,
    )
    prepared.registration = registration
    prepared.warnings.extend(field_warnings)

    if not fields:
        prepared.status = "no-fields"
        return prepared

    # A content crop must never cut through a configured field.  If it does,
    # retry once without cropping rather than silently mask the wrong region.
    outside = _fields_outside_page(preprocess, resolved)
    if outside and preprocess.transform.crop_box:
        prepared.warnings.append(
            f"page {page_number}: content crop would exclude field(s) "
            f"{', '.join(outside)}; leaving page geometry uncropped"
        )
        preprocess = preprocess_page(
            target_page,
            dataclass_replace(config.preprocess, crop="off"),
            dpi=config.reference_dpi,
        )
        prepared.warnings.extend(preprocess.warnings)
        prepared.transform = preprocess.transform
        prepared.deskew = (
            preprocess.deskew.to_manifest(page_number) if preprocess.raster else None
        )
        registration, resolved, field_warnings = _register_and_resolve(
            config,
            reference_page,
            target_page,
            page_number,
            config_dir,
            preprocess,
            fields,
            match.page_type,
            template.reference_page,
        )
        prepared.registration = registration
        prepared.warnings.extend(field_warnings)
        outside = _fields_outside_page(preprocess, resolved)
    if outside:
        prepared.warnings.append(
            f"page {page_number}: field(s) {', '.join(outside)} fall outside "
            "the target page"
        )

    prepared.fields = resolved
    if not any(item.status is None for item in resolved):
        prepared.status = "no-located-fields"
    else:
        prepared.status = "ready"
    return prepared
