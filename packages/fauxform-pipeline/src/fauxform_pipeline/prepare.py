"""Per-page recognition, registration and field resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import pymupdf

from fauxform_core import (
    Config,
    FieldConfig,
    PageMatch,
    PageTransform,
    StageError,
    pt_to_px,
    px_to_pt,
)
from fauxform_masking import ResolvedField, resolve_field_box
from fauxform_pages import recognize_page
from fauxform_pipeline.dynamic import ParsePlan, plan_for_page
from fauxform_pipeline.observe import (
    ObservedPage,
    normalized_target_image,
    observe_page,
)
from fauxform_pipeline.routing import fields_for_target_page, page_templates
from fauxform_preprocess import PreprocessResult, preprocess_page
from fauxform_registration import Registration, register_reference_to_target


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
    parse: ParsePlan | None = None
    observation: ObservedPage | None = None
    pii_candidates: list[dict[str, Any]] = field(default_factory=list)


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


def _reference_text_spans(reference_page: pymupdf.Page) -> list[dict[str, Any]]:
    """Return non-empty text spans on the reference page in its displayed frame."""
    spans: list[dict[str, Any]] = []
    try:
        data = reference_page.get_text("dict")
    except Exception:  # noqa: BLE001 - a malformed reference must not abort masking
        return spans
    rotation = int(reference_page.rotation) % 360
    matrix = reference_page.rotation_matrix if rotation else None
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = str(span.get("text") or "").strip()
                bbox = span.get("bbox")
                origin = span.get("origin")
                size = span.get("size")
                if not text or not bbox or len(bbox) != 4 or not origin or len(origin) != 2:
                    continue
                box = [float(value) for value in bbox]
                point = (float(origin[0]), float(origin[1]))
                if matrix is not None:
                    mapped = pymupdf.Rect(box) * matrix
                    box = [mapped.x0, mapped.y0, mapped.x1, mapped.y1]
                    mapped_origin = pymupdf.Point(point) * matrix
                    point = (mapped_origin.x, mapped_origin.y)
                spans.append(
                    {
                        "text": text,
                        "bbox": box,
                        "origin": point,
                        "size": float(size or 0.0),
                    }
                )
    return spans


def _reference_text_style(
    spans: list[dict[str, Any]],
    field_box: list[float] | None,
    registration: Registration | None,
    dpi: int,
) -> tuple[float | None, float | None, str | None]:
    """Return reference font size and target baseline for one field box.

    The reference page usually carries the original value text, which gives an
    exact type size and baseline even when the target is a scan.  Sizes are
    scaled by the registration and the baseline is mapped into the normalized
    target frame.  A box that overlaps no text (for example a blank template)
    returns ``(None, None, None)`` so the raster path can measure the ink.
    """
    if not field_box or len(field_box) != 4:
        return None, None, None
    best: tuple[tuple[float, float], float, float] | None = None
    for span in spans:
        size = float(span.get("size") or 0.0)
        if size <= 0.0:
            continue
        overlap = _overlap_area(field_box, list(span.get("bbox") or []))
        if overlap <= 0.0:
            continue
        key = (overlap, size)
        if best is None or key > best[0]:
            best = (key, size, float(span["origin"][1]))
    if best is None:
        return None, None, None
    _, size, baseline = best
    if registration is not None and registration.matrix is not None:
        center_x = (float(field_box[0]) + float(field_box[2])) / 2.0
        px, py = registration.apply(
            pt_to_px(center_x, dpi),
            pt_to_px(baseline, dpi),
        )
        baseline = px_to_pt(py, dpi)
        scale = float(registration.scale or 1.0)
        if scale > 0.0:
            size *= scale
    return round(float(size), 3), round(float(baseline), 3), "reference"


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
    spans = _reference_text_spans(reference_page)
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
        font_size_pt, baseline_pt, text_source = _reference_text_style(
            spans,
            field_config.box,
            registration,
            config.reference_dpi,
        )
        resolved.append(
            ResolvedField(
                field=field_config,
                box=box,
                anchor_score=score,
                page_type=page_type,
                reference_page=reference_number,
                box_source=preprocess.transform.unmap_box(box),
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
                text_source=text_source,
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
                heading=observed.heading,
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
        observation=observed,
    )

    prepared.parse = plan_for_page(config, prepared)
    if prepared.parse is not None and prepared.parse.fallback:
        prepared.status = "dynamic-fallback"
        return prepared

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
        prepared.observation = dataclass_replace(observed, preprocess=preprocess)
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
