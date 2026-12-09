"""Text-layer and raster masking paths."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from formmask_core import DESKEW_MIN_DEG, PageTransform
from formmask_core.config import Config, FieldConfig
from formmask_core.render import (
    apply_page_geometry,
    box_intersects_image,
    page_has_text_layer,
    page_is_image_backed,
    page_to_numpy,
    pixmap_to_numpy,
    pt_to_px,
    px_to_pt,
)
from formmask_generators import ValueCache, generate_value, make_signature_image
from formmask_masking.geometry import (
    box_has_page_area as _box_has_page_area,
)
from formmask_masking.geometry import (
    box_is_degenerate as _box_is_degenerate,
)
from formmask_masking.geometry import (
    display_box_to_text_frame as _display_box_to_text_frame,
)
from formmask_masking.geometry import (
    thin_rule_lines as _thin_rule_lines,
)
from formmask_masking.geometry import (
    widgets_in_box as _widgets_in_box,
)
from formmask_masking.models import (
    MaskedDocument,
    PageJob,
    PageMaskResult,
    ResolvedField,
    VerifyReport,
)
from formmask_masking.sanitize import sanitize_document as _sanitize_document
from formmask_masking.verify import verify_document
from formmask_preprocess import apply_transform_to_image, rotate_about_center
from formmask_registration import Registration, search_anchor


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


def find_span(
    page: pymupdf.Page,
    text: str,
    box: list[float] | None = None,
) -> dict[str, Any] | None:
    """Find the first span whose text contains the given string.

    When ``box`` is supplied only spans intersecting that field box are
    considered.  This avoids latching onto an earlier duplicate elsewhere on
    the page.
    """
    candidates = _find_spans(page, text, box)
    return candidates[0] if candidates else None


def _patch_for_text_frame(page: pymupdf.Page, patch: Image.Image) -> Image.Image:
    """Rotate a displayed-frame patch back into the page's text frame."""
    rotation = int(page.rotation) % 360
    if rotation == 0:
        return patch
    return patch.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)


def _image_bytes_for_text_frame(page: pymupdf.Page, image: Image.Image) -> bytes:
    """Encode an image oriented like the displayed page for the text frame."""
    prepared = _patch_for_text_frame(page, image.convert("RGBA"))
    bio = io.BytesIO()
    prepared.save(bio, format="PNG")
    return bio.getvalue()


def _image_file_for_text_frame(page: pymupdf.Page, path: Path) -> bytes:
    """Load ``path`` and return bytes oriented for the page's text frame."""
    if int(page.rotation) % 360 == 0:
        return path.read_bytes()
    with Image.open(path) as image:
        return _image_bytes_for_text_frame(page, image)


def _png_bytes_for_text_frame(page: pymupdf.Page, png: bytes) -> bytes:
    """Re-encode PNG bytes for insertion into the page's text frame."""
    if int(page.rotation) % 360 == 0:
        return png
    with Image.open(io.BytesIO(png)) as image:
        return _image_bytes_for_text_frame(page, image)


def _pil_font(size: float) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Return a PIL font, falling back to default if no TTF is found."""
    # Prefer DejaVu or a system sans font; no network downloads.
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, int(round(size)))
        except Exception:
            continue
    return ImageFont.load_default()


def _sample_glyph_color(gray: np.ndarray, mask: np.ndarray) -> tuple[int, int, int]:
    """Sample the darkest 5% of original glyph pixels from the colour image."""
    if not np.any(mask):
        return (0, 0, 0)
    vals = gray[mask]
    threshold = int(np.percentile(vals, 5))
    dark = vals <= threshold
    if not np.any(dark):
        return (0, 0, 0)
    return (0, 0, 0)


def _measure_ink_height(gray: np.ndarray, box_px: list[int], paper: int | None = None) -> float:
    """Return glyph bounding-box height in pixels inside ``box_px``.

    Rule rows (high horizontal ink coverage) are ignored.
    """
    x0, y0, x1, y1 = box_px
    roi = gray[y0:y1, x0:x1]
    if roi.size == 0:
        return float(y1 - y0) * 0.62
    paper = int(np.median(roi)) if paper is None else paper
    ink = (int(paper) - roi.astype(np.int16)) > 45

    # Drop rows that look like rules.
    row_coverage = ink.mean(axis=1)
    rule_rows = row_coverage > 0.55
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False

    rows = np.any(ink_clean, axis=1)
    if not np.any(rows):
        return float(y1 - y0) * 0.62
    ys = np.where(rows)[0]
    return float(ys[-1] - ys[0] + 1)


def _ink_bottom_px(
    gray: np.ndarray,
    box_px: list[int],
    paper: int | None = None,
) -> int | None:
    """Return y coordinate of the bottom-most original ink row inside ``box_px``.

    Rule rows are ignored.  Returns ``None`` if the box contains no ink.
    """
    x0, y0, x1, y1 = box_px
    roi = gray[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    paper = int(np.median(roi)) if paper is None else paper
    ink = (int(paper) - roi.astype(np.int16)) > 45

    row_coverage = ink.mean(axis=1)
    rule_rows = row_coverage > 0.55
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False

    rows = np.any(ink_clean, axis=1)
    if not np.any(rows):
        return None
    return int(y0 + int(np.where(rows)[0][-1]))


def _box_has_image_area(
    box: list[float] | None,
    page_img: np.ndarray,
    dpi: int,
) -> bool:
    if _box_is_degenerate(box) or page_img is None or page_img.size == 0:
        return False
    height, width = page_img.shape[:2]
    x0 = max(0, int(pt_to_px(float(box[0]), dpi)))
    y0 = max(0, int(pt_to_px(float(box[1]), dpi)))
    x1 = min(width, int(pt_to_px(float(box[2]), dpi)))
    y1 = min(height, int(pt_to_px(float(box[3]), dpi)))
    return x1 > x0 and y1 > y0


def _remove_widgets_in_box(page: pymupdf.Page, box: list[float]) -> list[dict[str, str]]:
    """Delete form widgets intersecting ``box`` and return their old values."""
    widgets = _widgets_in_box(page, box)
    values: list[dict[str, str]] = []
    for widget in widgets:
        try:
            name = str(widget.field_name or "")
        except Exception:  # noqa: BLE001 - malformed widgets should not abort masking
            name = ""
        try:
            value = str(widget.field_value or "")
        except Exception:  # noqa: BLE001
            value = ""
        values.append({"name": name, "value": value})
        page.delete_widget(widget)
    return values


def _insert_patch_image(
    page: pymupdf.Page,
    display_box: list[float],
    text_box: list[float],
    text: str,
    dpi: int,
    font_size_pt: float | None,
) -> None:
    patch = _raster_box_patch(
        page,
        display_box,
        text,
        display_box[3],
        dpi=dpi,
        font_size_pt=font_size_pt,
    )
    patch = _patch_for_text_frame(page, patch)
    bio = io.BytesIO()
    patch.save(bio, format="PNG")
    page.insert_image(pymupdf.Rect(text_box), stream=bio.getvalue())


def _raster_inpaint_and_draw(
    page_img: np.ndarray,
    box_pt: list[float],
    text: str,
    baseline_pt: float,
    dpi: int = 300,
    font_size_pt: float | None = None,
) -> np.ndarray:
    """Apply ink-mask inpaint and draw replacement text on a full-page RGB image."""
    if page_img is None or page_img.size == 0:
        return page_img
    img = page_img.copy()
    H, W = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)

    # Convert box to pixels with 4px pad.
    x0 = int(max(0, pt_to_px(box_pt[0], dpi) - 4))
    y0 = int(max(0, pt_to_px(box_pt[1], dpi) - 4))
    x1 = int(min(W, pt_to_px(box_pt[2], dpi) + 4))
    y1 = int(min(H, pt_to_px(box_pt[3], dpi) + 4))
    if x0 >= x1 or y0 >= y1:
        return img

    roi = gray[y0:y1, x0:x1]
    # Ink can cover more than half of a filled region; a median would then
    # report the ink color as paper.  The brightest decile is a better paper
    # estimate while still rejecting isolated noise.
    paper = int(np.percentile(roi, 90))
    ink = (int(paper) - roi.astype(np.int16)) > 45

    # Drop thin high-coverage rows and columns (rules), but keep filled
    # signature/stamp blocks so they are inpainted rather than silently
    # surviving.  A full-page background image otherwise makes the patch erase
    # column borders that pass through the field.
    max_rule_px = max(2, int(round(3.0 * dpi / 72.0)))
    rule_rows = _thin_rule_lines(ink.mean(axis=1), 0.55, max_rule_px)
    rule_columns = _thin_rule_lines(ink.mean(axis=0), 0.55, max_rule_px)
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False
    ink_clean[:, rule_columns] = False

    # Measure the original ink baseline before erasing.
    ink_bottom_px = _ink_bottom_px(gray, [x0, y0, x1, y1], paper=paper)
    box_h_px = pt_to_px(box_pt[3] - box_pt[1], dpi)
    if ink_bottom_px is None:
        ink_bottom_px = int(pt_to_px(box_pt[3], dpi) - 0.18 * box_h_px)

    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.dilate(ink_clean.astype(np.uint8) * 255, kernel, iterations=1)

    roi_color = img[y0:y1, x0:x1]
    inpainted = cv2.inpaint(roi_color, mask, 3, cv2.INPAINT_TELEA)
    img[y0:y1, x0:x1] = inpainted

    # Draw replacement text.
    if text:
        pil = Image.fromarray(img)
        draw = ImageDraw.Draw(pil)
        if font_size_pt is not None:
            font_px = font_size_pt * dpi / 72.0
        else:
            h_ink = _measure_ink_height(gray, [x0, y0, x1, y1], paper=paper)
            # Clamp the measured ink height to survive a bad measurement.
            lo = 0.6 * box_h_px * 0.62
            hi = 1.4 * box_h_px * 0.62
            h_ink = max(lo, min(hi, h_ink))
            # Helvetica/Arial cap height ≈ 0.72 em.
            font_px = h_ink / 0.72
        font_size = max(8, int(round(font_px)))
        font = _pil_font(font_size)
        # Color: darkest 5% of original glyph pixels.
        color = _sample_glyph_color(roi, ink.astype(bool))
        x = pt_to_px(box_pt[0], dpi)
        # Place the text so its glyph bounding-box bottom sits at the
        # measured original ink bottom, accounting for descenders.
        bbox = draw.textbbox((0, 0), text, font=font, anchor="ls")
        y = ink_bottom_px - bbox[3]
        draw.text((x, y), text, fill=color, font=font, anchor="ls")
        img = np.array(pil)

    return img


def _paste_overlay_image(
    page_img: np.ndarray,
    box_pt: list[float],
    image_path: Path,
    dpi: int = 300,
) -> np.ndarray:
    img = page_img.copy()
    H, W = img.shape[:2]
    x0 = int(max(0, pt_to_px(box_pt[0], dpi)))
    y0 = int(max(0, pt_to_px(box_pt[1], dpi)))
    x1 = int(min(W, pt_to_px(box_pt[2], dpi)))
    y1 = int(min(H, pt_to_px(box_pt[3], dpi)))
    bw = max(1, x1 - x0)
    bh = max(1, y1 - y0)
    overlay = Image.open(image_path).convert("RGBA")
    overlay.thumbnail((bw, bh), Image.Resampling.LANCZOS)
    # Paste preserving aspect, centered.
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2
    ow, oh = overlay.size
    paste_x = cx - ow // 2
    paste_y = cy - oh // 2
    pil = Image.fromarray(img)
    pil.paste(overlay, (paste_x, paste_y), overlay)
    return np.array(pil.convert("RGB"))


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
        (render_box or box)[3],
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

def _signature_png(field, cache, box: list[float], dpi: int = 300) -> bytes | None:
    """Return PNG bytes for the value that should replace a region field."""
    gen = field.generator or {}
    gtype = gen.get("type")
    if gtype == "overlay_image" or (gen.get("image") and gtype != "signature_scribble"):
        path = Path(gen.get("image", ""))
        return path.read_bytes() if path.exists() else None
    if gtype != "signature_scribble":
        return None
    w = max(120, int((box[2] - box[0]) * dpi / 72))
    h = max(50, int((box[3] - box[1]) * dpi / 72))
    seed = f"{getattr(cache, 'seed', field.name)}:{field.name}"
    img = make_signature_image(width=w, height=h, seed=seed)
    bio = io.BytesIO()
    img.save(bio, format="PNG")
    return bio.getvalue()


def _composite_png(page_img: np.ndarray, box: list[float], png: bytes, dpi: int = 300) -> np.ndarray:
    """Alpha-composite a PNG into the page raster inside ``box``."""
    img = page_img.copy()
    H, W = img.shape[:2]
    x0 = int(max(0, pt_to_px(box[0], dpi)))
    y0 = int(max(0, pt_to_px(box[1], dpi)))
    x1 = int(min(W, pt_to_px(box[2], dpi)))
    y1 = int(min(H, pt_to_px(box[3], dpi)))
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    base = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).convert("RGBA")
    sig = Image.open(io.BytesIO(png)).convert("RGBA").resize((bw, bh), Image.Resampling.LANCZOS)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(sig, (x0, y0), sig)
    out = Image.alpha_composite(base, layer).convert("RGB")
    return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


def _raster_box_patch(
    page: pymupdf.Page,
    box: list[float],
    text: str,
    baseline_pt: float,
    dpi: int = 300,
    font_size_pt: float | None = None,
) -> Image.Image:
    """Render only ``box``, erase existing ink, draw ``text``, and return a PIL image."""
    rect = pymupdf.Rect(box) & page.rect
    if rect.is_empty:
        return Image.new("RGB", (1, 1), "white")
    matrix = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    pix = page.get_pixmap(matrix=matrix, clip=rect)
    patch = pixmap_to_numpy(pix)
    # The patch is clipped to the page, so express the field box in patch
    # points.  Keep the real dpi: font_size_pt is a PDF point size and must be
    # scaled to patch pixels, not treated as pixels at the render resolution.
    local_box = [
        float(box[0] - rect.x0),
        float(box[1] - rect.y0),
        float(box[2] - rect.x0),
        float(box[3] - rect.y0),
    ]
    patch = _raster_inpaint_and_draw(
        patch,
        local_box,
        text,
        local_box[3],
        dpi=dpi,
        font_size_pt=font_size_pt,
    )
    return Image.fromarray(patch)


def process_field(
    field: FieldConfig,
    box: list[float],
    cache: ValueCache,
    page_img: np.ndarray | None,
    page: pymupdf.Page,
    dpi: int = 300,
) -> dict[str, Any]:
    """Apply masking for one field; return field manifest row."""
    def base_row() -> dict[str, Any]:
        return {
            "name": field.name,
            "page": field.page,
            "kind": field.kind,
            "box_ref": field.box,
            "box_target": box,
            "old_text": "",
            "new_text": "",
            "generator": field.generator.get("type", "blank"),
            "status": "unknown",
            "verify": field.verify,
            "image_backed": True,
            "visible_patch": False,
            "old_widget_values": [],
        }

    if _box_is_degenerate(box):
        row = base_row()
        row["status"] = "degenerate-box"
        return row, page_img
    if not _box_has_image_area(box, page_img, dpi):
        row = base_row()
        row["status"] = "outside-page"
        return row, page_img

    old_text = page.get_textbox(pymupdf.Rect(box)).strip()
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    status = "unknown"
    visible_patch = True

    if field.kind == "blank":
        ok = False
        if page_has_text_layer(page) and old_text:
            ok = _mask_text_path(page, box, old_text, "")
            status = "erased" if ok else "erased-raster"
        if not ok or not page_has_text_layer(page):
            page_img = _raster_inpaint_and_draw(page_img, box, "", box[3], dpi=dpi, font_size_pt=field.font_size_pt)
            status = "erased-raster"
        new_text = ""
    elif field.kind == "text":
        if page_has_text_layer(page) and old_text:
            ok = _mask_text_path(page, box, old_text, value)
            if ok:
                status = "replaced"
                new_text = value
            else:
                page_img = _raster_inpaint_and_draw(page_img, box, value, box[3], dpi=dpi, font_size_pt=field.font_size_pt)
                status = "replaced-raster"
                new_text = value
        else:
            page_img = _raster_inpaint_and_draw(page_img, box, value, box[3], dpi=dpi, font_size_pt=field.font_size_pt)
            status = "replaced-raster"
            new_text = value
    elif field.kind == "region":
        page_img = _raster_inpaint_and_draw(
            page_img, box, "", box[3], dpi=dpi, font_size_pt=field.font_size_pt
        )
        png = _signature_png(field, cache, box, dpi=dpi)
        if png:
            page_img = _composite_png(page_img, box, png, dpi=dpi)
            status = "replaced-signature"
        else:
            status = "erased"
        new_text = ""
    elif field.kind == "overlay_image":
        image_path = Path(field.generator.get("image", ""))
        if image_path.exists():
            page_img = _paste_overlay_image(page_img, box, image_path, dpi=dpi)
            status = "overlay"
            new_text = value
        else:
            status = "overlay-missing"
            new_text = value
            visible_patch = False

    row = base_row()
    row.update(
        {
            "old_text": old_text,
            "new_text": new_text,
            "status": status,
            "visible_patch": visible_patch,
        }
    )
    return row, page_img


def process_field_text_layer(
    field: FieldConfig,
    box: list[float],
    cache: ValueCache,
    page: pymupdf.Page,
    warnings: list[str],
    dpi: int = 300,
    image_backed: bool = False,
) -> dict[str, Any]:
    """Apply masking for one field on a text-layer page; return manifest row.

    ``box`` is in the page's displayed frame.  PyMuPDF text and redaction APIs
    expect the unrotated text frame, so boxes are converted before text
    lookups and mapped back for patches.  Image-backed pages additionally get
    a local inpainted patch so visible scan ink cannot survive an invisible OCR
    text layer.
    """
    display_box = [float(value) for value in box]
    text_box = _display_box_to_text_frame(page, display_box)
    local_image_backed = image_backed or box_intersects_image(page, text_box)
    image_backed = local_image_backed

    def base_row() -> dict[str, Any]:
        return {
            "name": field.name,
            "page": field.page,
            "kind": field.kind,
            "box_ref": field.box,
            "box_target": display_box,
            "old_text": "",
            "new_text": "",
            "generator": field.generator.get("type", "blank"),
            "status": "unknown",
            "raster_fallback": False,
            "verify": field.verify,
            "image_backed": image_backed,
            "visible_patch": False,
            "old_widget_values": [],
        }

    if _box_is_degenerate(display_box):
        row = base_row()
        row["status"] = "degenerate-box"
        return row
    if not _box_has_page_area(display_box, page):
        row = base_row()
        row["status"] = "outside-page"
        return row

    old_text = page.get_textbox(pymupdf.Rect(text_box)).strip()
    widget_values = _remove_widgets_in_box(page, text_box)
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    status = "unknown"
    new_text = ""
    raster_fallback = False
    visible_patch = False

    if field.kind == "text":
        ok = False
        if old_text:
            ok = _mask_text_path(
                page,
                text_box,
                old_text,
                value,
                render_mode=3 if image_backed else 0,
            )
        if image_backed:
            if old_text and not ok:
                _redact_spans_in_box(page, text_box)
            _insert_patch_image(
                page,
                display_box,
                text_box,
                value,
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            visible_patch = True
        elif ok:
            status = "replaced"
            new_text = value
        else:
            if old_text:
                _redact_spans_in_box(page, text_box)
            _insert_patch_image(
                page,
                display_box,
                text_box,
                value,
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            visible_patch = True
            warnings.append(f"field {field.name} fell back to raster patch on text page")
    elif field.kind == "blank":
        ok = False
        if old_text:
            ok = _mask_text_path(page, text_box, old_text, "")
        if not ok:
            ok = _redact_spans_in_box(page, text_box)
        if image_backed:
            _insert_patch_image(
                page,
                display_box,
                text_box,
                "",
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            status = "erased-raster"
            new_text = ""
            raster_fallback = True
            visible_patch = True
        elif ok:
            status = "erased"
            new_text = ""
        else:
            _insert_patch_image(
                page,
                display_box,
                text_box,
                "",
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            status = "erased-raster"
            new_text = ""
            raster_fallback = True
            visible_patch = True
            warnings.append(f"field {field.name} fell back to raster patch on text page")
    elif field.kind == "region":
        _redact_region_bands(
            page,
            text_box,
            field.erase_graphics,
            dpi=dpi,
            font_size_pt=field.font_size_pt,
            render_box=display_box,
        )
        png = _signature_png(field, cache, display_box, dpi=dpi)
        if png:
            page.insert_image(
                pymupdf.Rect(text_box),
                stream=_png_bytes_for_text_frame(page, png),
            )
            status = "replaced-signature"
        else:
            status = "erased"
        new_text = ""
        visible_patch = True
    elif field.kind == "overlay_image":
        image_path = Path(field.generator.get("image", ""))
        if image_path.exists():
            if old_text:
                _redact_spans_in_box(page, text_box)
            if image_backed:
                _insert_patch_image(
                    page,
                    display_box,
                    text_box,
                    "",
                    dpi=dpi,
                    font_size_pt=field.font_size_pt,
                )
                visible_patch = True
            page.insert_image(
                pymupdf.Rect(text_box),
                stream=_image_file_for_text_frame(page, image_path),
            )
            status = "overlay"
            new_text = value
        else:
            status = "overlay-missing"
            new_text = value
            warnings.append(
                f"field {field.name} overlay image is missing: "
                f"{field.generator.get('image', '')}"
            )

    row = base_row()
    row.update(
        {
            "old_text": old_text,
            "new_text": new_text,
            "status": status,
            "raster_fallback": raster_fallback,
            "visible_patch": visible_patch,
            "old_widget_values": widget_values,
        }
    )
    return row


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
    page_img = page_to_numpy(page, dpi=dpi)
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

    if has_transform:
        page_img = apply_transform_to_image(page_img, transform, dpi)
    elif legacy and mode in ("straighten", "rotate-back"):
        # Legacy callers pass a raw image and expect the engine to deskew it.
        page_img = rotate_about_center(page_img, angle)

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
    cx, cy = page_width / 2.0, page_height / 2.0
    field_boxes = [
        (item.field, item.box, item.anchor_score, item.box_source)
        for item in located_fields
    ]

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
        row, page_img = process_field(field, box, cache, page_img, page, dpi=dpi)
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
        result.links = _mapped_links(page, transform if has_transform else None)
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

        result.sanitize = _sanitize_document(doc)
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
