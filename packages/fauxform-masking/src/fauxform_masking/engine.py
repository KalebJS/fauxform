"""Text-layer and raster masking paths."""

from __future__ import annotations

import io
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image

from fauxform_core import DESKEW_MIN_DEG, PageTransform
from fauxform_core.config import Config, FieldConfig
from fauxform_core.render import (
    apply_page_geometry,
    page_has_text_layer,
    page_is_image_backed,
    page_to_numpy,
    pt_to_px,
    px_to_pt,
)
from fauxform_generators import ValueCache
from fauxform_masking.field_ops import process_field, process_field_text_layer
from fauxform_masking.models import (
    MaskedDocument,
    PageJob,
    PageMaskResult,
    ResolvedField,
    VerifyReport,
)
from fauxform_masking.sanitize import sanitize_document as _sanitize_document
from fauxform_masking.verify import verify_document
from fauxform_preprocess import apply_transform_to_image, rotate_about_center
from fauxform_registration import Registration, search_anchor


def _mapped_links(
    page: pymupdf.Page,
    transform: PageTransform | None,
) -> list[dict[str, Any]]:
    """Return link annotations mapped into the normalized page frame."""
    links: list[dict[str, Any]] = []
    for link in page.get_links():
        item = dict(link)
        source_box = item.get("from")
        if transform is not None and not transform.is_identity and source_box is not None:
            item["from"] = pymupdf.Rect(
                transform.map_box(list(pymupdf.Rect(source_box)))
            )
        links.append(item)
    return links


def _replace_page_with_image(
    doc: pymupdf.Document,
    page_index: int,
    image: Image.Image,
    page_size: tuple[float, float] | None = None,
    links: list[dict[str, Any]] | None = None,
) -> int:
    """Replace a page with an image page, preserving its links.

    Returns the number of link annotations restored on the new page.
    """
    page = doc[page_index]
    width, height = page_size or (page.rect.width, page.rect.height)
    rect = pymupdf.Rect(0.0, 0.0, width, height)
    bio = io.BytesIO()
    image.save(bio, format="PNG")
    img_bytes = bio.getvalue()

    # Insert new page after, then delete old to preserve order.
    new_index = page_index + 1
    new_page = doc.new_page(width=width, height=height, pno=new_index)
    new_page.insert_image(rect, stream=img_bytes)
    restored = 0
    for link in links or []:
        try:
            new_page.insert_link(dict(link))
        except Exception:  # noqa: BLE001 - a malformed link must not abort masking
            continue
        restored += 1
    doc.delete_page(page_index)
    return restored


def _resolve_box(
    field: FieldConfig,
    tgt_page: pymupdf.Page,
    config: Config,
    registration: Registration,
    config_dir: Path,
    tgt_image: np.ndarray | None = None,
) -> tuple[list[float] | None, float | None, str | None]:
    """Return the normalized target box in points, anchor score and warning.

    The registration matrix maps reference pixels to normalized target pixels,
    so absolute boxes are mapped corner-by-corner and reduced to their
    axis-aligned bounds.  Score is ``None`` for absolute boxes because no
    anchor matching happened.
    """
    if field.anchor is None:
        dpi = config.reference_dpi
        corners = [
            (field.box[0], field.box[1]),
            (field.box[2], field.box[1]),
            (field.box[2], field.box[3]),
            (field.box[0], field.box[3]),
        ]
        mapped = [
            registration.apply(pt_to_px(x, dpi), pt_to_px(y, dpi))
            for x, y in corners
        ]
        xs = [point[0] for point in mapped]
        ys = [point[1] for point in mapped]
        return [
            px_to_pt(min(xs), dpi),
            px_to_pt(min(ys), dpi),
            px_to_pt(max(xs), dpi),
            px_to_pt(max(ys), dpi),
        ], None, None

    search_radius = int(config.get_default("search_radius", 60))
    min_score = float(config.get_default("min_anchor_score", 0.72))
    box, score, warn = search_anchor(
        tgt_page,
        field.anchor,
        field.box,
        config.reference_dpi,
        registration,
        config_dir,
        search_radius=search_radius,
        min_anchor_score=min_score,
        tgt_image=tgt_image,
    )
    return box, score, warn


def resolve_field_box(
    field: FieldConfig,
    tgt_page: pymupdf.Page,
    config: Config,
    registration: Registration,
    config_dir: Path,
    tgt_image: np.ndarray | None = None,
) -> tuple[list[float] | None, float | None, str | None]:
    """Public field-box resolver used by stage harnesses and the pipeline."""
    return _resolve_box(
        field,
        tgt_page,
        config,
        registration,
        config_dir,
        tgt_image=tgt_image,
    )


def _rotate_point(
    x: float,
    y: float,
    angle_deg: float,
    cx: float,
    cy: float,
) -> tuple[float, float]:
    """Rotate a point about (cx, cy)."""
    m = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    point = np.array([[[x, y]]], np.float32)
    mapped = cv2.transform(point, m).reshape(-1, 2)[0]
    return float(mapped[0]), float(mapped[1])


def _rotate_box(box: list[float], angle_deg: float, cx: float, cy: float) -> list[float]:
    """Rotate a box about (cx, cy) and return its axis-aligned bounds."""
    m = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    corners = np.array(
        [
            [[box[0], box[1]]],
            [[box[2], box[1]]],
            [[box[2], box[3]]],
            [[box[0], box[3]]],
        ],
        np.float32,
    )
    t = cv2.transform(corners, m).reshape(-1, 2)
    return [float(t[:, 0].min()), float(t[:, 1].min()), float(t[:, 0].max()), float(t[:, 1].max())]


def _deskew_mode(config) -> str:
    preprocess_deskew = getattr(getattr(config, "preprocess", None), "deskew", None)
    raw = str(preprocess_deskew or config.get_default("deskew", "straighten") or "off").lower()
    return raw if raw in ("straighten", "rotate-back", "off") else "straighten"


def _unlocated_row(
    resolved: ResolvedField,
    page_index: int,
    page_type: str | None,
    reference_page: int | None,
) -> dict[str, Any]:
    """Manifest row for a configured field that could not be located."""
    field = resolved.field
    status = resolved.status or "not-located"
    return {
        "name": field.name,
        "page": page_index + 1,
        "kind": field.kind,
        "box_ref": field.box,
        "box_target": None,
        "box_source": None,
        "old_text": "",
        "new_text": "",
        "generator": field.generator.get("type", "blank"),
        "status": status,
        "verify": field.verify,
        "redaction_style": field.redaction_style,
        "source": field.source,
        "pii_type": field.pii_type,
        "confidence": field.confidence,
        "image_backed": False,
        "visible_patch": False,
        "old_widget_values": [],
        "raster_fallback": False,
        "page_type": page_type,
        "reference_page": reference_page,
        "anchor_score": resolved.anchor_score,
        "verify_errors": [
            "configured field could not be located on the target page"
        ],
    }


def _append_missing_expected_rows(
    result: PageMaskResult,
    expected_fields: list[str],
    page_index: int,
    page_type: str | None,
    reference_page: int | None,
) -> None:
    """Add a failing row for every expected field the engine did not process."""
    seen = {str(row.get("name")) for row in result.fields}
    for name in expected_fields:
        if name in seen:
            continue
        seen.add(name)
        result.fields.append(
            {
                "name": name,
                "page": page_index + 1,
                "kind": "unknown",
                "box_ref": None,
                "box_target": None,
                "box_source": None,
                "old_text": "",
                "new_text": "",
                "generator": "blank",
                "status": "not-located",
                "verify": True,
                "redaction_style": "erase",
                "source": "manual",
                "pii_type": None,
                "confidence": None,
                "image_backed": False,
                "visible_patch": False,
                "old_widget_values": [],
                "raster_fallback": False,
                "page_type": page_type,
                "reference_page": reference_page,
                "anchor_score": None,
                "verify_errors": [
                    "configured field was not processed for this page"
                ],
            }
        )
        result.warnings.append(
            f"page {page_index + 1}: configured field {name} was not processed"
        )


def mask_page(
    doc: pymupdf.Document,
    page_index: int,
    resolved_fields: list[ResolvedField],
    cache: ValueCache,
    config: Config,
    registration: Registration | None = None,
    page_type: str | None = None,
    reference_page: int | None = None,
    dpi: int = 300,
    transform: PageTransform | None = None,
    deskew: dict[str, Any] | None = None,
    expected_fields: list[str] | None = None,
) -> PageMaskResult:
    """Apply one page's fields and normalization, returning its result.

    Text-layer pages are edited in the page's original text frame and then
    normalized with ``/Rotate``/``/CropBox``.  Image-only pages return a new
    full-page raster; the caller replaces the page after every page has been
    prepared so document page indices stay stable during the loop.
    """
    page = doc[page_index]
    result = PageMaskResult(
        page=page_index + 1,
        page_type=page_type,
        reference_page=reference_page,
        transform=transform,
    )
    has_transform = transform is not None and not transform.is_identity
    located_fields = [resolved for resolved in resolved_fields if not resolved.status]
    for resolved in resolved_fields:
        if resolved.status:
            result.fields.append(
                _unlocated_row(resolved, page_index, page_type, reference_page)
            )
            result.warnings.append(
                f"page {page_index + 1}: field {resolved.field.name} is "
                f"{resolved.status}; nothing was masked"
            )

    if page_has_text_layer(page):
        image_backed = page_is_image_backed(page)
        if transform is not None and abs(transform.deskew_deg) >= DESKEW_MIN_DEG:
            result.warnings.append(
                f"page {page_index + 1}: deskew is not applied to text-layer pages"
            )
        if transform is not None and transform.perspective_quad is not None:
            result.warnings.append(
                f"page {page_index + 1}: perspective is not applied to text-layer pages"
            )
        for resolved in located_fields:
            source_box = resolved.box_source if resolved.box_source is not None else resolved.box
            row = process_field_text_layer(
                resolved.field,
                source_box,
                cache,
                page,
                result.warnings,
                dpi=dpi,
                image_backed=image_backed,
            )
            row["page"] = page_index + 1
            row["page_type"] = page_type
            row["reference_page"] = reference_page
            row["anchor_score"] = resolved.anchor_score
            row["box_target"] = list(resolved.box)
            row["box_source"] = list(source_box)
            if row.get("status") in ("outside-page", "degenerate-box"):
                result.warnings.append(
                    f"page {page_index + 1}: field {resolved.field.name} has "
                    f"{row['status']}; nothing was masked"
                )
            result.fields.append(row)
        if has_transform:
            apply_page_geometry(page, transform)
        _append_missing_expected_rows(
            result,
            expected_fields or [],
            page_index,
            page_type,
            reference_page,
        )
        result.page_size = (page.rect.width, page.rect.height)
        return result

    # Image-only pages: full-page raster path.
    legacy = transform is None
    mode = "off"
    angle = 0.0
    applied = 0.0

    if legacy:
        angle = float(registration.angle_deg or 0.0) if registration is not None else 0.0
        mode = _deskew_mode(config) if abs(angle) >= DESKEW_MIN_DEG else "off"
        applied = angle
    else:
        if deskew is not None:
            mode = str(deskew.get("mode") or "off")
            angle = float(deskew.get("angle_deg") or 0.0)
            applied = float(transform.deskew_deg or 0.0)
        elif abs(transform.deskew_deg) >= DESKEW_MIN_DEG:
            mode = _deskew_mode(config)
            angle = float(transform.deskew_deg)
            applied = angle
        if mode in ("straighten", "rotate-back") and abs(applied) < DESKEW_MIN_DEG:
            mode = "off"

    page_width = (
        float(transform.normalized_width)
        if transform is not None and transform.normalized_width is not None
        else page.rect.width
    )
    page_height = (
        float(transform.normalized_height)
        if transform is not None and transform.normalized_height is not None
        else page.rect.height
    )

    # Nothing to draw, deskew or normalize: leave the page untouched instead
    # of rendering a full 300 dpi raster only to discard it.
    if not located_fields and not has_transform and mode == "off":
        _append_missing_expected_rows(
            result,
            expected_fields or [],
            page_index,
            page_type,
            reference_page,
        )
        return result

    page_img = page_to_numpy(page, dpi=dpi)
    if has_transform:
        page_img = apply_transform_to_image(page_img, transform, dpi)
    elif legacy and mode in ("straighten", "rotate-back"):
        # Legacy callers pass a raw image and expect the engine to deskew it.
        page_img = rotate_about_center(page_img, angle)

    cx, cy = page_width / 2.0, page_height / 2.0
    field_boxes = [
        (item.field, item.box, item.anchor_score, item.box_source)
        for item in located_fields
    ]
    reference_style = {
        item.field.name: (item.font_size_pt, item.baseline_pt)
        for item in located_fields
    }

    if legacy and mode in ("straighten", "rotate-back") and registration is not None:
        # Rotating the mapped box and taking its bounds inflates the box, which
        # feeds a too-large font size to the raster text measurement.  Keep
        # the rotated centre but restore the reference size x scale.
        resized = []
        for field, box, score, source_box in field_boxes:
            rotated_box = _rotate_box(box, angle, cx, cy)
            box_w = (field.box[2] - field.box[0]) * registration.scale
            box_h = (field.box[3] - field.box[1]) * registration.scale
            rcx = (rotated_box[0] + rotated_box[2]) / 2.0
            rcy = (rotated_box[1] + rotated_box[3]) / 2.0
            resized.append(
                (
                    field,
                    [rcx - box_w / 2, rcy - box_h / 2, rcx + box_w / 2, rcy + box_h / 2],
                    score,
                    source_box,
                )
            )
        field_boxes = resized

    for field, box, score, source_box in field_boxes:
        reference_font, reference_baseline = reference_style.get(
            field.name,
            (None, None),
        )
        row, page_img = process_field(
            field,
            box,
            cache,
            page_img,
            page,
            dpi=dpi,
            reference_font_size_pt=reference_font,
            reference_baseline_pt=reference_baseline,
        )
        row["page"] = page_index + 1
        row["page_type"] = page_type
        row["reference_page"] = reference_page
        row["anchor_score"] = score
        row["box_target"] = list(box)
        row["box_source"] = list(source_box) if source_box is not None else list(box)
        if row.get("status") == "overlay-missing":
            result.warnings.append(
                f"page {page_index + 1}: field {field.name} overlay image is "
                f"missing: {field.generator.get('image', '')}"
            )
        elif row.get("status") in ("outside-page", "degenerate-box"):
            result.warnings.append(
                f"page {page_index + 1}: field {field.name} has {row['status']}; "
                "nothing was masked"
            )
        result.fields.append(row)

    if mode == "rotate-back" and abs(applied) >= DESKEW_MIN_DEG:
        page_img = rotate_about_center(page_img, -applied)
        for row in result.fields:
            if row.get("box_target"):
                row["box_target"] = _rotate_box(row["box_target"], -applied, cx, cy)
            baseline = row.get("baseline_pt")
            draw_x = row.get("draw_x_pt")
            if baseline is not None and draw_x is not None:
                row["draw_x_pt"], row["baseline_pt"] = _rotate_point(
                    float(draw_x),
                    float(baseline),
                    -applied,
                    cx,
                    cy,
                )

    _append_missing_expected_rows(
        result,
        expected_fields or [],
        page_index,
        page_type,
        reference_page,
    )
    if located_fields or has_transform or mode != "off":
        result.deskew = {
            "page": page_index + 1,
            "mode": mode,
            "angle_deg": round(angle, 2),
        }
        result.image = Image.fromarray(page_img)
        result.raster = True
        result.page_size = (page_width, page_height)
        links = _mapped_links(page, transform if has_transform else None)
        if (
            has_transform
            and mode == "rotate-back"
            and abs(applied) >= DESKEW_MIN_DEG
        ):
            # The raster is rotated back to its pre-deskew orientation, so
            # link hotspots belong in that frame too.  Mapping without the
            # deskew step avoids rotating the box through a second bounding
            # rectangle (which would inflate it).
            links = _mapped_links(
                page,
                dataclass_replace(transform, deskew_deg=0.0),
            )
        result.links = links
    return result


def mask_document(
    input_path: Path,
    output_path: Path,
    config: Config,
    jobs: list[PageJob],
    cache: ValueCache,
    dpi: int = 300,
) -> MaskedDocument:
    """Apply prepared page jobs and save the masked document."""
    doc = pymupdf.open(str(input_path))
    result = MaskedDocument()
    # Widgets are removed either while masking their field box or later by
    # sanitize; count the input up front so the report covers both paths.
    initial_widgets = sum(len(list(page.widgets())) for page in doc)
    pending_images: list[
        tuple[int, Image.Image, tuple[float, float] | None, list[dict[str, Any]]]
    ] = []
    try:
        for job in sorted(jobs, key=lambda item: item.page_index):
            page_result = mask_page(
                doc,
                job.page_index,
                job.fields,
                cache,
                config,
                job.registration,
                page_type=job.page_type,
                reference_page=job.reference_page,
                dpi=dpi,
                transform=job.transform,
                deskew=job.deskew,
                expected_fields=job.expected_fields,
            )
            result.page_results[job.page_index] = page_result
            result.fields.extend(page_result.fields)
            result.warnings.extend(page_result.warnings)
            if page_result.deskew is not None:
                result.deskew.append(page_result.deskew)
            if page_result.image is not None:
                pending_images.append(
                    (
                        job.page_index,
                        page_result.image,
                        page_result.page_size,
                        page_result.links,
                    )
                )

        # Raster replacement inserts and deletes a page.  Apply replacements
        # in reverse order so earlier page indices remain valid.
        restored_links = 0
        for page_index, image, page_size, links in sorted(
            pending_images, key=lambda item: item[0], reverse=True
        ):
            restored_links += _replace_page_with_image(
                doc, page_index, image, page_size, links
            )

        widgets_remaining = sum(len(list(page.widgets())) for page in doc)
        result.sanitize = _sanitize_document(
            doc,
            widgets_removed_earlier=initial_widgets - widgets_remaining,
            links_restored=restored_links,
        )
        result.sanitize["raster_links_restored"] = restored_links
        doc.save(str(output_path), garbage=4, deflate=True)
    finally:
        doc.close()
    return result


__all__ = [
    "DESKEW_MIN_DEG",
    "MaskedDocument",
    "PageJob",
    "PageMaskResult",
    "ResolvedField",
    "VerifyReport",
    "mask_document",
    "mask_page",
    "process_field",
    "process_field_text_layer",
    "resolve_field_box",
    "verify_document",
]
