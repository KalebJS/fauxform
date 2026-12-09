"""Small page/box geometry helpers shared by masking and verification."""

from __future__ import annotations

from typing import Any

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


__all__ = [
    "box_has_page_area",
    "box_is_degenerate",
    "display_box_to_text_frame",
    "widgets_in_box",
]
