"""Text-layer masking: span lookup, redaction and rule-aware bands."""

from __future__ import annotations

import io
import math
from typing import Any

import pymupdf

from formmask_masking.raster_layer import _patch_for_text_frame, _raster_box_patch


def map_font(font_name: str) -> str:
    """Map a span font name to a PyMuPDF built-in font name."""
    name = (font_name or "").lower().replace("-", "").replace(" ", "")
    if "courier" in name:
        return "Cour"
    if "times" in name:
        if "bold" in name and "italic" in name:
            return "Tibi"
        if "bold" in name:
            return "Tibo"
        if "italic" in name:
            return "Tiit"
        return "Tiro"
    # Default to Helvetica variants.
    if "bold" in name and ("italic" in name or "oblique" in name):
        return "Hebo"
    if "bold" in name:
        return "Hebo"
    if "italic" in name or "oblique" in name:
        return "Heit"
    return "Helv"


def rgb_from_int(color: int) -> tuple[float, float, float]:
    """Convert 0xRRGGBB integer to (r,g,b) floats in [0,1]."""
    r = ((color >> 16) & 0xFF) / 255.0
    g = ((color >> 8) & 0xFF) / 255.0
    b = (color & 0xFF) / 255.0
    return (r, g, b)


def _span_matches_box(span: dict[str, Any], box: list[float], pad: float = 5.0) -> bool:
    """Return ``True`` when a span intersects ``box`` within a loose tolerance."""
    sx0, sy0, sx1, sy1 = span["bbox"]
    bx0, by0, bx1, by1 = box
    return not (
        sx1 < bx0 - pad
        or sx0 > bx1 + pad
        or sy1 < by0 - pad
        or sy0 > by1 + pad
    )


def _find_spans(
    page: pymupdf.Page,
    text: str,
    box: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Return every span containing ``text``, optionally limited to ``box``.

    The line direction is copied onto each result under ``_line_dir`` so text
    replacement can preserve rotated writing direction.
    """
    if not text:
        return []
    found: list[dict[str, Any]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            line_dir = tuple(line.get("dir") or (1.0, 0.0))
            for span in line.get("spans", []):
                if text not in span.get("text", ""):
                    continue
                if box is not None and not _span_matches_box(span, box):
                    continue
                candidate = dict(span)
                candidate["_line_dir"] = line_dir
                found.append(candidate)
    return found


def _redact_spans_in_box(
    page: pymupdf.Page,
    box: list[float],
    *,
    graphics: int | None = None,
    images: int = pymupdf.PDF_REDACT_IMAGE_PIXELS,
) -> bool:
    """Redact every text span whose bbox intersects ``box``."""
    rect = pymupdf.Rect(box)
    blocks = page.get_text("dict")["blocks"]
    found = False
    for block in blocks:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                sx0, sy0, sx1, sy1 = span["bbox"]
                if (
                    sx1 < rect.x0 - 5
                    or sx0 > rect.x1 + 5
                    or sy1 < rect.y0 - 5
                    or sy0 > rect.y1 + 5
                ):
                    continue
                page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
                found = True
    if found:
        options: dict[str, Any] = {"images": images}
        if graphics is not None:
            options["graphics"] = graphics
        page.apply_redactions(**options)
    return found


def _line_rotation(line_dir: tuple[float, float]) -> tuple[int, float | None]:
    """Map an extracted line direction to insert_text ``rotate``/``morph``.

    Returns ``(quarter_turn, None)`` for text near a cardinal direction and
    ``(0, angle_deg)`` for arbitrary rotations, where the angle is
    counter-clockwise in PDF coordinates.
    """
    dx, dy = (float(value) for value in line_dir)
    if not math.isfinite(dx) or not math.isfinite(dy) or (dx == 0.0 and dy == 0.0):
        return 0, None
    angle = math.degrees(math.atan2(-dy, dx))
    quarter = int(round(angle / 90.0)) * 90 % 360
    delta = abs(((angle - quarter + 180.0) % 360.0) - 180.0)
    if delta <= 0.5:
        return quarter, None
    return 0, angle


def _mask_text_path(
    page: pymupdf.Page,
    box: list[float],
    old_text: str,
    new_text: str,
    render_mode: int = 0,
) -> bool:
    candidates = _find_spans(page, old_text, box)
    if not candidates:
        return False
    old_stripped = old_text.strip()
    primary = next(
        (
            span
            for span in candidates
            if str(span.get("text", "")).strip() == old_stripped
        ),
        candidates[0],
    )
    for span in candidates:
        page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
    if not new_text:
        return True
    options: dict[str, Any] = {
        "fontname": map_font(primary["font"]),
        "fontsize": primary["size"],
        "color": rgb_from_int(primary["color"]),
        "render_mode": render_mode,
    }
    rotate, morph_angle = _line_rotation(
        tuple(primary.get("_line_dir") or (1.0, 0.0))
    )
    if morph_angle is None:
        options["rotate"] = rotate
    else:
        options["morph"] = (
            pymupdf.Point(primary["origin"]),
            pymupdf.Matrix(morph_angle),
        )
    page.insert_text(primary["origin"], new_text, **options)
    return True


def _rule_y_positions(page: pymupdf.Page, box: list[float]) -> list[float]:
    """Return y coordinates of horizontal rules that cross ``box``.

    A rule is a vector path whose bounding rectangle is very thin and
    substantially wider than the box.
    """
    bx0, by0, bx1, by1 = box
    box_width = bx1 - bx0
    positions: list[float] = []
    for d in page.get_drawings():
        rect = d.get("rect")
        if rect is None:
            continue
        # PyMuPDF Rect is normalised; width/height may be 0 for degenerate lines.
        if rect.height >= 2 or rect.width <= 1.25 * box_width:
            continue
        rx0, ry0, rx1, ry1 = rect
        # Must cross the box horizontally and pass through its vertical range.
        if rx1 <= bx0 or rx0 >= bx1:
            continue
        cy = (ry0 + ry1) / 2.0
        if by0 < cy < by1:
            positions.append(cy)
    # Deduplicate within 1 pt and sort.
    positions.sort()
    deduped: list[float] = []
    for y in positions:
        if not deduped or abs(y - deduped[-1]) > 1.0:
            deduped.append(y)
    return deduped


def _band_boxes(box: list[float], rule_ys: list[float], inset: float = 1.5) -> list[list[float]]:
    """Split ``box`` into horizontal bands between ``rule_ys``.

    Each band is inset by ``inset`` points from the neighbouring rule so the
    redaction region does not touch the rule itself.
    """
    bx0, by0, bx1, by1 = box
    bounds = [by0] + sorted(rule_ys) + [by1]
    bands: list[list[float]] = []
    for i in range(len(bounds) - 1):
        top = bounds[i]
        bottom = bounds[i + 1]
        if i > 0:
            top += inset
        if i + 1 < len(bounds) - 1:
            bottom -= inset
        if bottom > top:
            bands.append([bx0, top, bx1, bottom])
    return bands


def _redact_region_bands(
    page: pymupdf.Page,
    box: list[float],
    erase_graphics: str,
    dpi: int = 300,
    font_size_pt: float | None = None,
    render_box: list[float] | None = None,
) -> None:
    """Erase the inside of a region field while keeping crossing rules."""
    rect = pymupdf.Rect(box)

    if erase_graphics == "none":
        # Remove extractable text but keep drawing objects in the content
        # stream.  This preserves PDF structure, not the visible result: the
        # local patch below still replaces the field visually.  Use "bands" or
        # "touched" when the old vector data itself must be removed.
        _redact_spans_in_box(
            page,
            box,
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
            images=pymupdf.PDF_REDACT_IMAGE_NONE,
        )
        bands: list[list[float]] = []
    elif erase_graphics == "touched":
        bands = [list(rect)]
    else:  # default "bands"
        rules = _rule_y_positions(page, box)
        bands = _band_boxes(box, rules)
        if not bands:
            bands = [list(rect)]

    # Capture and inpaint the visible patch *before* redaction erases image
    # pixels.  Rendering after PDF_REDACT_IMAGE_PIXELS turns colored scan
    # paper inside the region into a white rectangle, while rendering after
    # add_redact_annot draws the pending redaction boxes as ink.
    patch = _raster_box_patch(
        page,
        render_box or box,
        "",
        dpi=dpi,
        font_size_pt=font_size_pt,
    )
    patch = _patch_for_text_frame(page, patch)
    bio = io.BytesIO()
    patch.save(bio, format="PNG")

    for band in bands:
        page.add_redact_annot(pymupdf.Rect(band), fill=False)

    if bands:
        page.apply_redactions(
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
        )

    # Paste the local, inpainted patch over the whole box. This covers any
    # 1-2 px slivers left at band edges, guarantees the visual result even if
    # a path object survived, and keeps the original paper color.
    page.insert_image(rect, stream=bio.getvalue())
