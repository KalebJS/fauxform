"""Text-layer masking: character selection, redaction and rule-aware bands."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from typing import Any

import pymupdf

from fauxform_masking.raster_layer import _patch_for_text_frame, _raster_box_patch


@dataclass(frozen=True)
class ValueChar:
    """One extracted character and the span style it belongs to."""

    text: str
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    span: dict[str, Any]
    line_dir: tuple[float, float]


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


def _chars_in_box(page: pymupdf.Page, box: list[float]) -> list[ValueChar]:
    """Return characters whose glyph centre lies inside ``box``.

    A field box may graze a label row by a fraction of a point.  PyMuPDF's
    ``get_textbox`` and clip queries are intersection-based and return the
    whole intersecting span/word, which pulls label text into the value.  A
    centre test keeps only the glyphs belonging to the field while still
    supporting values split across spans, font changes or comb cells.
    """
    rect = pymupdf.Rect(box)
    if rect.is_empty or rect.width <= 0 or rect.height <= 0:
        return []
    chars: list[ValueChar] = []
    for block in page.get_text("rawdict", clip=rect)["blocks"]:
        for line in block.get("lines", []):
            line_dir = tuple(float(value) for value in (line.get("dir") or (1.0, 0.0)))
            for span in line.get("spans", []):
                for char in span.get("chars", []):
                    text = str(char.get("c") or "")
                    if not text or text in ("\n", "\r"):
                        continue
                    bbox = char.get("bbox")
                    origin = char.get("origin")
                    if not bbox or len(bbox) != 4 or not origin or len(origin) != 2:
                        continue
                    x0, y0, x1, y1 = (float(value) for value in bbox)
                    cx = (x0 + x1) / 2.0
                    cy = (y0 + y1) / 2.0
                    if not (
                        rect.x0 - 0.01 <= cx <= rect.x1 + 0.01
                        and rect.y0 - 0.01 <= cy <= rect.y1 + 0.01
                    ):
                        continue
                    chars.append(
                        ValueChar(
                            text=text,
                            bbox=(x0, y0, x1, y1),
                            origin=(float(origin[0]), float(origin[1])),
                            span=span,
                            line_dir=line_dir,  # type: ignore[arg-type]
                        )
                    )
    return chars


def _chars_text(chars: list[ValueChar]) -> str:
    """Return the selected characters in extraction order."""
    return "".join(char.text for char in chars)


def _primary_span(
    chars: list[ValueChar],
) -> tuple[dict[str, Any], tuple[float, float]] | None:
    """Return the span style shared by the most selected characters."""
    counts: dict[int, tuple[int, int, dict[str, Any], tuple[float, float]]] = {}
    for index, char in enumerate(chars):
        key = id(char.span)
        if key in counts:
            count, first, span, line_dir = counts[key]
            counts[key] = (count + 1, first, span, line_dir)
        else:
            counts[key] = (1, index, char.span, char.line_dir)
    if not counts:
        return None
    _, _, span, line_dir = max(counts.values(), key=lambda item: (item[0], -item[1]))
    return span, line_dir


def _span_font_size(chars: list[ValueChar]) -> float | None:
    """Return the primary span's font size in points, when valid."""
    primary = _primary_span(chars)
    if primary is None:
        return None
    try:
        size = float(primary[0].get("size") or 0.0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(size) or size <= 0.0:
        return None
    return size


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


def _char_redact_rect(char: ValueChar) -> pymupdf.Rect:
    """Return a redaction rect tight enough not to clip a neighbouring line.

    PyMuPDF's char bbox is the full ascender-to-descender line box, not the
    glyph ink.  Redacting that box can erase a label whose descenders touch
    the value's line height.  For horizontal text, keep the glyph's horizontal
    extent but bound the vertical extent around the baseline.
    """
    x0, y0, x1, y1 = char.bbox
    bbox = pymupdf.Rect(x0, y0, x1, y1)
    if abs(char.line_dir[1]) > 0.15:
        return bbox
    try:
        size = float(char.span.get("size") or 0.0)
    except (TypeError, ValueError):
        return bbox
    if not math.isfinite(size) or size <= 0.0:
        return bbox
    top = max(y0, char.origin[1] - 0.75 * size)
    bottom = min(y1, char.origin[1] + 0.30 * size)
    if bottom <= top:
        return bbox
    return pymupdf.Rect(x0, top, x1, bottom)


def _redact_chars(page: pymupdf.Page, chars: list[ValueChar]) -> bool:
    """Redact only the selected glyphs; never whole adjacent spans."""
    found = False
    for char in chars:
        if not char.text.strip():
            continue
        page.add_redact_annot(_char_redact_rect(char), fill=False)
        found = True
    if found:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
    return found


def _max_width_for_dir(
    box: list[float],
    origin: tuple[float, float],
    line_dir: tuple[float, float],
) -> float:
    """Return the usable width from ``origin`` along the text direction."""
    dx, dy = line_dir
    if abs(dy) <= 0.15:
        return max(1.0, float(box[2]) - float(origin[0]))
    if abs(dx) <= 0.15:
        return max(1.0, float(box[3]) - float(origin[1]))
    return max(1.0, max(float(box[2]) - float(box[0]), float(box[3]) - float(box[1])))


def _mask_chars(
    page: pymupdf.Page,
    chars: list[ValueChar],
    new_text: str,
    box: list[float],
    render_mode: int = 0,
) -> bool:
    """Redact ``chars`` and insert ``new_text`` at the first glyph origin.

    Style comes from the span covering the most selected characters, so a
    value split across fonts keeps the majority size/colour.  Text that would
    overflow the field box is shrunk by at most 10%.
    """
    if not chars:
        return False
    primary = _primary_span(chars)
    if primary is None:
        return False
    span, line_dir = primary
    _redact_chars(page, chars)
    if not new_text:
        return True

    font_name = map_font(str(span.get("font") or ""))
    try:
        font_size = float(span.get("size") or 0.0)
    except (TypeError, ValueError):
        font_size = 0.0
    if not math.isfinite(font_size) or font_size <= 0.0:
        font_size = 10.0

    origin = chars[0].origin
    max_width = _max_width_for_dir(box, origin, line_dir)
    try:
        length = float(
            pymupdf.get_text_length(new_text, fontname=font_name, fontsize=font_size)
        )
    except Exception:  # noqa: BLE001 - unknown font metrics should not abort masking
        length = 0.0
    if length > max_width > 0.0:
        fitted = font_size * max_width / length
        # Do not shrink far below the original size; a readable overhang is
        # better than changing the form's apparent type scale.
        minimum = min(font_size, max(4.0, 0.9 * font_size))
        font_size = max(minimum, fitted)

    options: dict[str, Any] = {
        "fontname": font_name,
        "fontsize": font_size,
        "color": rgb_from_int(int(span.get("color") or 0)),
        "render_mode": render_mode,
    }
    rotate, morph_angle = _line_rotation(line_dir)
    point = pymupdf.Point(origin)
    if morph_angle is None:
        options["rotate"] = rotate
    else:
        options["morph"] = (point, pymupdf.Matrix(morph_angle))
    try:
        page.insert_text(point, new_text, **options)
    except Exception:  # noqa: BLE001 - caller falls back to a raster patch
        return False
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
