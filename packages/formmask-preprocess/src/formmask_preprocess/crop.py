"""Detect non-document space and return a content crop box."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import pymupdf

from formmask_core.render import page_has_text_layer, page_to_numpy, px_to_pt
from formmask_core.schemas import PageTransform
from formmask_preprocess.imageops import rotate_quarter

_FULL_PAGE_COVERAGE = 0.995
_MIN_CROP_COVERAGE = 0.05


@dataclass(frozen=True)
class CropResult:
    """Content crop detection result, in oriented-frame PDF points."""

    box: tuple[float, float, float, float] | None = None
    coverage: float = 1.0
    method: str = "none"
    warning: str | None = None


def _oriented_size(page: pymupdf.Page, rotation_deg: int) -> tuple[float, float]:
    rect = page.rect
    if int(rotation_deg) % 360 in (90, 270):
        return rect.height, rect.width
    return rect.width, rect.height


def _text_boxes(page: pymupdf.Page, rotation_deg: int) -> list[pymupdf.Rect]:
    transform = PageTransform(
        rotation_deg=rotation_deg,
        source_width=page.rect.width,
        source_height=page.rect.height,
    )
    rects: list[pymupdf.Rect] = []
    for block in page.get_text("dict")["blocks"]:
        bbox = block.get("bbox")
        if bbox is None:
            continue
        displayed = pymupdf.Rect(bbox) * page.rotation_matrix
        clipped = displayed & page.rect
        if clipped.is_empty:
            continue
        mapped = transform.map_box(list(clipped))
        rects.append(pymupdf.Rect(mapped))

    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None:
            continue
        displayed = pymupdf.Rect(rect) * page.rotation_matrix
        clipped = displayed & page.rect
        if clipped.is_empty:
            continue
        mapped = transform.map_box(list(clipped))
        rects.append(pymupdf.Rect(mapped))
    return rects


def _raster_boxes_image(image: np.ndarray, dpi: int) -> pymupdf.Rect | None:
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = binary > 0
    if ink.mean() < 1e-5:
        return None
    rows = np.where(ink.sum(axis=1) >= 2)[0]
    cols = np.where(ink.sum(axis=0) >= 2)[0]
    if rows.size == 0 or cols.size == 0:
        return None
    return pymupdf.Rect(
        px_to_pt(float(cols[0]), dpi),
        px_to_pt(float(rows[0]), dpi),
        px_to_pt(float(cols[-1] + 1), dpi),
        px_to_pt(float(rows[-1] + 1), dpi),
    )


def _raster_boxes(
    page: pymupdf.Page,
    rotation_deg: int,
    dpi: int,
) -> pymupdf.Rect | None:
    image = rotate_quarter(page_to_numpy(page, dpi=dpi), rotation_deg)
    return _raster_boxes_image(image, dpi)


def analyze_crop(
    page: pymupdf.Page,
    margin_pt: float = 6.0,
    rotation_deg: int = 0,
    dpi: int = 150,
    raster_image: np.ndarray | None = None,
) -> CropResult:
    """Return the content crop box in oriented-frame points.

    ``raster_image`` may supply an already oriented and perspective-corrected
    raster page, avoiding a second render and keeping the crop frame aligned
    with the transform.
    """
    page_width, page_height = _oriented_size(page, rotation_deg)
    page_area = page_width * page_height
    if page_area <= 0:
        return CropResult(method="invalid-page")

    content: pymupdf.Rect | None = None
    if page_has_text_layer(page):
        rects = _text_boxes(page, rotation_deg)
        if rects:
            content = rects[0]
            for rect in rects[1:]:
                content |= rect
        method = "text-bounds"
    elif raster_image is not None:
        content = _raster_boxes_image(raster_image, dpi)
        method = "raster-ink"
    else:
        content = _raster_boxes(page, rotation_deg, dpi=dpi)
        method = "raster-ink"

    if content is None:
        return CropResult(method="empty")

    x0 = max(0.0, content.x0 - margin_pt)
    y0 = max(0.0, content.y0 - margin_pt)
    x1 = min(page_width, content.x1 + margin_pt)
    y1 = min(page_height, content.y1 + margin_pt)
    if x1 <= x0 or y1 <= y0:
        return CropResult(method="empty")

    coverage = (x1 - x0) * (y1 - y0) / page_area
    if coverage >= _FULL_PAGE_COVERAGE:
        return CropResult(box=None, coverage=coverage, method="full-page")
    if coverage <= _MIN_CROP_COVERAGE:
        return CropResult(
            box=None,
            coverage=coverage,
            method="rejected",
            warning=(
                f"content crop would keep only {coverage:.1%} of the page; "
                "leaving page geometry unchanged"
            ),
        )
    insets = (x0, y0, page_width - x1, page_height - y1)
    if all(inset <= 1.0 for inset in insets):
        return CropResult(box=None, coverage=coverage, method="full-page")
    return CropResult(
        box=(x0, y0, x1, y1),
        coverage=coverage,
        method=method,
    )


def detect_content_box(
    page: pymupdf.Page,
    margin_pt: float = 6.0,
    rotation_deg: int = 0,
    dpi: int = 150,
) -> list[float] | None:
    """Return ``[x0, y0, x1, y1]`` PDF points for the document content."""
    result = analyze_crop(
        page,
        margin_pt=margin_pt,
        rotation_deg=rotation_deg,
        dpi=dpi,
    )
    return list(result.box) if result.box is not None else None
