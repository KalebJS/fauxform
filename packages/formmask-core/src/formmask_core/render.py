"""Render PDF pages to/from numpy/PIL images using PyMuPDF conventions."""

from __future__ import annotations

import numpy as np
import pymupdf
from PIL import Image

from formmask_core.schemas import PageTransform

# A text page becomes "image-backed" once a displayed image covers a
# meaningful part of it.  Searchable scans are normally one full-page image.
IMAGE_BACKED_MIN_COVERAGE = 0.25


def page_to_numpy(page: pymupdf.Page, dpi: int = 150) -> np.ndarray:
    """Render page to RGB numpy array (H, W, 3), uint8."""
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return np.array(img)


def page_has_text_layer(page: pymupdf.Page) -> bool:
    """Return ``True`` when the page carries extractable text."""
    return len(page.get_text().strip()) > 0


def page_image_coverage(page: pymupdf.Page) -> float:
    """Return the approximate fraction of the page covered by images.

    ``page.get_image_info()`` reports image bboxes in the unrotated page
    frame; only the area ratio matters here, so rotated pages work without
    remapping each rect.  Overlapping placements can over-count, which is
    acceptable for the conservative image-backed check below.
    """
    width, height = page.rect.width, page.rect.height
    page_area = width * height
    if page_area <= 0:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if bbox is None:
            continue
        x0, y0, x1, y1 = (float(value) for value in bbox)
        covered += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return min(1.0, covered / page_area)


def page_is_image_backed(
    page: pymupdf.Page,
    min_coverage: float = IMAGE_BACKED_MIN_COVERAGE,
) -> bool:
    """Return ``True`` when a page has a significant background image."""
    return page_image_coverage(page) >= min_coverage


def box_image_overlap(page: pymupdf.Page, box: list[float]) -> float:
    """Return the fraction of ``box`` covered by displayed images.

    ``box`` uses the page's unrotated text frame, matching
    ``page.get_image_info()`` bboxes.  Overlapping placements can over-count;
    the result is clamped to 1.
    """
    if len(box) != 4:
        return 0.0
    rect = pymupdf.Rect(box)
    area = rect.get_area()
    if area <= 0:
        return 0.0
    covered = 0.0
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if bbox is None:
            continue
        intersection = pymupdf.Rect(bbox) & rect
        if not intersection.is_empty:
            covered += intersection.get_area()
    return min(1.0, covered / area)


def box_intersects_image(page: pymupdf.Page, box: list[float]) -> bool:
    """Return ``True`` when any displayed image intersects ``box``."""
    return box_image_overlap(page, box) > 0.0


def pixmap_to_numpy(pix: pymupdf.Pixmap) -> np.ndarray:
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return np.array(img)


def numpy_to_pil(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(arr)


def page_rect_in_points(page: pymupdf.Page) -> pymupdf.Rect:
    return page.rect


def apply_page_geometry(page: pymupdf.Page, transform: PageTransform) -> None:
    """Apply a transform's orientation and crop to a text page.

    ``/Rotate`` and ``/CropBox`` preserve the text layer and vector content.
    Deskew is intentionally not applied: that would require rasterizing the
    page, so raster pages use their own image path.
    """
    if transform.is_identity:
        return
    if transform.rotation_deg:
        page.set_rotation((page.rotation + transform.rotation_deg) % 360)
    if transform.crop_box is not None:
        crop_display = pymupdf.Rect(transform.crop_box)
        crop_frame = crop_display * page.derotation_matrix
        cropbox = page.cropbox
        crop_media = pymupdf.Rect(
            crop_frame.x0 + cropbox.x0,
            crop_frame.y0 + cropbox.y0,
            crop_frame.x1 + cropbox.x0,
            crop_frame.y1 + cropbox.y0,
        )
        crop_media = crop_media & page.mediabox
        if not crop_media.is_empty:
            page.set_cropbox(crop_media)


def pt_to_px(pt: float, dpi: int) -> float:
    return pt * dpi / 72.0


def px_to_pt(px: float, dpi: int) -> float:
    return px * 72.0 / dpi
