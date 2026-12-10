"""Small page/box geometry helpers shared by masking and verification."""

from __future__ import annotations

from typing import Any

import numpy as np
import pymupdf


def display_box_to_text_frame(page: pymupdf.Page, box: list[float]) -> list[float]:
    """Convert a displayed-page box to PyMuPDF's unrotated text frame."""
    if int(page.rotation) % 360 == 0:
        return [float(value) for value in box]
    mapped = pymupdf.Rect(box) * page.derotation_matrix
    return [float(mapped.x0), float(mapped.y0), float(mapped.x1), float(mapped.y1)]


def box_is_degenerate(box: list[float] | None) -> bool:
    if not box or len(box) != 4:
        return True
    x0, y0, x1, y1 = (float(value) for value in box)
    return x1 <= x0 or y1 <= y0


def box_has_page_area(box: list[float] | None, page: pymupdf.Page) -> bool:
    if box_is_degenerate(box):
        return False
    rect = pymupdf.Rect(box) & page.rect
    return rect.width > 0.01 and rect.height > 0.01


def widgets_in_box(page: pymupdf.Page, box: list[float]) -> list[Any]:
    rect = pymupdf.Rect(box)
    widgets: list[Any] = []
    for widget in page.widgets():
        if pymupdf.Rect(widget.rect).intersects(rect):
            widgets.append(widget)
    return widgets


INK_DELTA = 45
"""Gray-level distance from paper that counts as visible ink."""


def _dominant_gray(values: np.ndarray) -> int:
    """Return the most common gray level, smoothed to survive scan noise."""
    if values.size == 0:
        return 255
    clipped = np.clip(values, 0, 255).astype(np.uint8)
    hist = np.bincount(clipped.ravel(), minlength=256).astype(np.float64)
    kernel = np.array([1.0, 2.0, 3.0, 2.0, 1.0], dtype=np.float64)
    kernel /= kernel.sum()
    hist = np.convolve(hist, kernel, mode="same")
    return int(np.argmax(hist))


def estimate_paper_gray(
    gray: np.ndarray,
    box_px: tuple[int, int, int, int] | None = None,
    min_pixels: int = 256,
) -> int:
    """Estimate paper luminance from outside ``box_px`` or the whole image.

    A field box can be almost entirely ink (a filled stamp, a dark sticker, a
    redaction block).  Estimating paper from inside the box then reports ink
    as paper and the ink mask finds nothing.  Pixels outside the box are
    normally untouched paper, even when the page is ink-heavy.
    """
    if gray.size == 0:
        return 255
    if box_px is not None:
        x0, y0, x1, y1 = box_px
        height, width = gray.shape[:2]
        x0 = max(0, min(width, x0))
        x1 = max(0, min(width, x1))
        y0 = max(0, min(height, y0))
        y1 = max(0, min(height, y1))
        outside = np.concatenate(
            [
                gray[:y0, :].ravel(),
                gray[y1:, :].ravel(),
                gray[y0:y1, :x0].ravel(),
                gray[y0:y1, x1:].ravel(),
            ]
        )
        if outside.size >= min_pixels:
            return _dominant_gray(outside)
    return _dominant_gray(gray)


def thin_rule_lines(
    coverage: np.ndarray,
    threshold: float,
    max_thickness: int = 4,
) -> np.ndarray:
    """Mark rows/columns that look like thin rules rather than filled shapes.

    A filled signature or stamp often spans the full width (or height) of the
    field for many rows; only short runs are treated as form rules to keep.
    """
    candidate = coverage > threshold
    keep = np.zeros_like(candidate, dtype=bool)
    start: int | None = None
    for index, value in enumerate(candidate):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if index - start <= max_thickness:
                keep[start:index] = True
            start = None
    if start is not None and len(candidate) - start <= max_thickness:
        keep[start:] = True
    return keep


__all__ = [
    "INK_DELTA",
    "box_has_page_area",
    "box_is_degenerate",
    "display_box_to_text_frame",
    "estimate_paper_gray",
    "thin_rule_lines",
    "widgets_in_box",
]
