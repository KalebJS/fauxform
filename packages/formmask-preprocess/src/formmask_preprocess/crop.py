"""Detect non-document space and return a content crop box."""

from __future__ import annotations

import pymupdf


def detect_content_box(page: pymupdf.Page, margin_pt: float = 6.0) -> list[float] | None:
    """Return ``[x0, y0, x1, y1]`` PDF points for the document content.

    Raster pages will use contour/min-area-rect detection. Text pages will use
    the union of text and vector drawing bounds so the text layer survives a
    CropBox. Return ``None`` when the page already fits the content.
    """
    raise NotImplementedError("content crop detection is planned for the preprocessing phase")
