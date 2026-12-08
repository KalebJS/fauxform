"""Text-layer and raster masking paths."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from formmask.anchors import search_anchor
from formmask.config import Config, FieldConfig
from formmask.generators import ValueCache, generate_value, make_signature_image, seed_for
from formmask.registration import Registration
from formmask.render import page_to_numpy, pixmap_to_numpy, pt_to_px, px_to_pt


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


def find_span(page: pymupdf.Page, text: str) -> dict[str, Any] | None:
    """Find the first span whose text contains the given string."""
    if not text:
        return None
    blocks = page.get_text("dict")["blocks"]
    for block in blocks:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if text in span.get("text", ""):
                    return span
    return None


def page_has_text_layer(page: pymupdf.Page) -> bool:
    return len(page.get_text().strip()) > 0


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
    ink = (paper - roi) > 45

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
    ink = (paper - roi) > 45

    row_coverage = ink.mean(axis=1)
    rule_rows = row_coverage > 0.55
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False

    rows = np.any(ink_clean, axis=1)
    if not np.any(rows):
        return None
    return int(y0 + int(np.where(rows)[0][-1]))


def _raster_inpaint_and_draw(
    page_img: np.ndarray,
    box_pt: list[float],
    text: str,
    baseline_pt: float,
    dpi: int = 300,
    font_size_pt: float | None = None,
) -> np.ndarray:
    """Apply ink-mask inpaint and draw replacement text on a full-page RGB image."""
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
    paper = int(np.median(roi))
    ink = (paper - roi) > 45

    # Drop rows with high ink coverage (rules).
    row_coverage = ink.mean(axis=1)
    rule_rows = row_coverage > 0.55
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False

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


def _replace_page_with_image(doc: pymupdf.Document, page_index: int, image: Image.Image) -> None:
    """Replace a page in doc with a new page containing only the given image."""
    page = doc[page_index]
    rect = page.rect
    bio = io.BytesIO()
    image.save(bio, format="PNG")
    img_bytes = bio.getvalue()

    # Insert new page after, then delete old to preserve order.
    new_index = page_index + 1
    new_page = doc.new_page(width=rect.width, height=rect.height, pno=new_index)
    new_page.insert_image(rect, stream=img_bytes)
    doc.delete_page(page_index)


def _resolve_box(
    field: FieldConfig,
    tgt_page: pymupdf.Page,
    config: Config,
    registration: Registration,
    config_dir: Path,
) -> tuple[list[float] | None, float | None, str | None]:
    """Return target box in points, anchor score, warning.

    Score is ``None`` for absolute boxes because no anchor matching happened.
    """
    if field.anchor is None:
        # Map absolute reference box through registration.  The registration
        # matrix is estimated on pixels, so convert in and out of pixel space;
        # feeding it points silently scales the offset by dpi/72.
        scale = max(registration.scale, 0.001)
        dpi = config.reference_dpi
        x0, y0 = registration.apply(pt_to_px(field.box[0], dpi), pt_to_px(field.box[1], dpi))
        x1, y1 = registration.apply(pt_to_px(field.box[2], dpi), pt_to_px(field.box[3], dpi))
        x0, y0 = px_to_pt(x0, dpi), px_to_pt(y0, dpi)
        x1, y1 = px_to_pt(x1, dpi), px_to_pt(y1, dpi)
        # Enforce positive width/height by scaling sizes.
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        hw = (field.box[2] - field.box[0]) / 2 * scale
        hh = (field.box[3] - field.box[1]) / 2 * scale
        return [cx - hw, cy - hh, cx + hw, cy + hh], None, None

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
    )
    return box, score, warn


def _redact_spans_in_box(page: pymupdf.Page, box: list[float]) -> bool:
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
        page.apply_redactions()
    return found


def _mask_text_path(
    page: pymupdf.Page,
    box: list[float],
    old_text: str,
    new_text: str,
) -> bool:
    span = find_span(page, old_text)
    if span is None:
        return False
    # Ensure the span we found is inside the expected box (loose tolerance).
    sx0, sy0, sx1, sy1 = span["bbox"]
    bx0, by0, bx1, by1 = box
    if sx1 < bx0 - 5 or sx0 > bx1 + 5 or sy1 < by0 - 5 or sy0 > by1 + 5:
        return False
    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
    page.apply_redactions()
    page.insert_text(
        span["origin"],
        new_text,
        fontname=map_font(span["font"]),
        fontsize=span["size"],
        color=rgb_from_int(span["color"]),
    )
    return True


def _background_is_plain_white(page: pymupdf.Page, box: list[float], dpi: int = 150) -> bool:
    """Return True if the pixels just outside ``box`` are plain white (mean >= 250)."""
    img = page_to_numpy(page, dpi=dpi)
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    pad = 4
    x0 = int(max(0, pt_to_px(box[0], dpi) - pad))
    y0 = int(max(0, pt_to_px(box[1], dpi) - pad))
    x1 = int(min(W, pt_to_px(box[2], dpi) + pad))
    y1 = int(min(H, pt_to_px(box[3], dpi) + pad))
    if x1 <= x0 or y1 <= y0:
        return True
    region = gray[y0:y1, x0:x1]
    # Mask the ring just outside the field box (not the box interior).
    box_x0 = int(pt_to_px(box[0], dpi) - x0)
    box_y0 = int(pt_to_px(box[1], dpi) - y0)
    box_x1 = int(pt_to_px(box[2], dpi) - x0)
    box_y1 = int(pt_to_px(box[3], dpi) - y0)
    mask = np.zeros_like(region, dtype=bool)
    mask[:pad, :] = True
    mask[-pad:, :] = True
    mask[pad:-pad, :max(0, box_x0)] = True
    mask[pad:-pad, min(box_x1, region.shape[1] - pad):] = True
    if not np.any(mask):
        return True
    return int(np.mean(region[mask])) >= 250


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
) -> None:
    """Erase the inside of a region field while keeping crossing rules."""
    rect = pymupdf.Rect(box)

    if erase_graphics == "none":
        bands: list[list[float]] = []
    elif erase_graphics == "touched":
        bands = [list(rect)]
    else:  # default "bands"
        rules = _rule_y_positions(page, box)
        bands = _band_boxes(box, rules)
        if not bands:
            bands = [list(rect)]

    for band in bands:
        page.add_redact_annot(pymupdf.Rect(band), fill=False)

    if bands:
        page.apply_redactions(
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
            images=pymupdf.PDF_REDACT_IMAGE_REMOVE,
        )

    # Always paste a local, inpainted raster patch over the whole box. This
    # covers any 1-2 px slivers left at band edges and guarantees the visual
    # result even if a path object survived.
    patch = _raster_box_patch(page, box, "", box[3], dpi=dpi, font_size_pt=font_size_pt)
    bio = io.BytesIO()
    patch.save(bio, format="PNG")
    page.insert_image(rect, stream=bio.getvalue())




DESKEW_MIN_DEG = 0.15


def _rotate_image(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate a page raster about its centre, replicating the paper edge."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
    return cv2.warpAffine(
        img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )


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
    raw = str(config.get_default("deskew", "straighten") or "off").lower()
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
    rect = pymupdf.Rect(box)
    matrix = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    pix = page.get_pixmap(matrix=matrix, clip=rect)
    patch = pixmap_to_numpy(pix)
    h, w = patch.shape[:2]
    # Work in 1px == 1pt so the box maps directly to the patch pixels.
    patch = _raster_inpaint_and_draw(
        patch,
        [0.0, 0.0, float(w), float(h)],
        text,
        float(h),
        dpi=72,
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
    old_text = page.get_textbox(pymupdf.Rect(box)).strip()
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    status = "unknown"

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

    return {
        "name": field.name,
        "page": field.page,
        "kind": field.kind,
        "box_ref": field.box,
        "box_target": box,
        "old_text": old_text,
        "new_text": new_text,
        "generator": field.generator.get("type", "blank"),
        "status": status,
        "verify": field.verify,
    }, page_img


def process_field_text_layer(
    field: FieldConfig,
    box: list[float],
    cache: ValueCache,
    page: pymupdf.Page,
    warnings: list[str],
    dpi: int = 300,
) -> dict[str, Any]:
    """Apply masking for one field on a text-layer page; return manifest row."""
    old_text = page.get_textbox(pymupdf.Rect(box)).strip()
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    status = "unknown"
    new_text = ""
    raster_fallback = False

    if field.kind == "text":
        ok = False
        if old_text:
            ok = _mask_text_path(page, box, old_text, value)
        if ok:
            status = "replaced"
            new_text = value
        else:
            patch = _raster_box_patch(page, box, value, box[3], dpi=dpi, font_size_pt=field.font_size_pt)
            bio = io.BytesIO()
            patch.save(bio, format="PNG")
            page.insert_image(pymupdf.Rect(box), stream=bio.getvalue())
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            warnings.append(f"field {field.name} fell back to raster patch on text page")
    elif field.kind == "blank":
        ok = False
        if old_text:
            ok = _mask_text_path(page, box, old_text, "")
        if not ok:
            ok = _redact_spans_in_box(page, box)
        if ok:
            status = "erased"
            new_text = ""
        else:
            patch = _raster_box_patch(page, box, "", box[3], dpi=dpi, font_size_pt=field.font_size_pt)
            bio = io.BytesIO()
            patch.save(bio, format="PNG")
            page.insert_image(pymupdf.Rect(box), stream=bio.getvalue())
            status = "erased-raster"
            new_text = ""
            raster_fallback = True
            warnings.append(f"field {field.name} fell back to raster patch on text page")
    elif field.kind == "region":
        _redact_region_bands(
            page,
            box,
            field.erase_graphics,
            dpi=dpi,
            font_size_pt=field.font_size_pt,
        )
        png = _signature_png(field, cache, box, dpi=dpi)
        if png:
            page.insert_image(pymupdf.Rect(box), stream=png)
            status = "replaced-signature"
        else:
            status = "erased"
        new_text = ""
    elif field.kind == "overlay_image":
        image_path = Path(field.generator.get("image", ""))
        if image_path.exists():
            page.insert_image(pymupdf.Rect(box), filename=str(image_path))
            status = "overlay"
            new_text = value
        else:
            status = "overlay-missing"
            new_text = value

    return {
        "name": field.name,
        "page": field.page,
        "kind": field.kind,
        "box_ref": field.box,
        "box_target": box,
        "old_text": old_text,
        "new_text": new_text,
        "generator": field.generator.get("type", "blank"),
        "status": status,
        "raster_fallback": raster_fallback,
        "verify": field.verify,
    }


def process_document(
    input_path: Path,
    output_path: Path,
    config: Config,
    registration: Registration,
    config_dir: Path,
    run_seed: int | str,
) -> dict[str, Any]:
    """Process one PDF and return its manifest record."""
    import hashlib

    sha_in = hashlib.sha256(input_path.read_bytes()).hexdigest()
    doc = pymupdf.open(str(input_path))
    warnings: list[str] = []
    if registration.warning:
        warnings.append(registration.warning)

    fields_out: list[dict[str, Any]] = []
    deskew_log: list[dict[str, Any]] = []
    # Group fields by page.
    pages_with_fields: dict[int, list[tuple[FieldConfig, list[float], float | None]]] = {}
    doc_seed = seed_for(config.name, input_path.name, run_seed)
    cache = ValueCache(doc_seed)

    for field in config.fields:
        page_index = field.page - 1
        box, score, warn = _resolve_box(field, doc[page_index], config, registration, config_dir)
        if warn:
            warnings.append(warn)
        if box is None:
            warnings.append(f"could not locate field {field.name}")
            continue
        pages_with_fields.setdefault(page_index, []).append((field, box, score))

    for page_index, field_list in pages_with_fields.items():
        page = doc[page_index]
        if page_has_text_layer(page):
            # Text-layer pages are always processed in PDF space.
            for field, box, score in field_list:
                row = process_field_text_layer(field, box, cache, page, warnings, dpi=300)
                row["anchor_score"] = score
                fields_out.append(row)
        else:
            # Image-only pages: full-page raster path.
            page_img = page_to_numpy(page, dpi=300)
            angle = float(registration.angle_deg or 0.0)
            mode = _deskew_mode(config) if abs(angle) >= DESKEW_MIN_DEG else "off"
            cx, cy = page.rect.width / 2.0, page.rect.height / 2.0
            if mode in ("straighten", "rotate-back"):
                # Undo the page's rotation so every box is axis-aligned again.
                page_img = _rotate_image(page_img, angle)
                # Rotating the mapped box and taking its bounds inflates the
                # box (a tilted 202x18 rect becomes ~202x29), which then feeds
                # a too-large font size to the raster text measurement.  The
                # deskewed frame is pure translation+scale, so keep the rotated
                # centre and restore the exact reference size x scale.
                resized = []
                for f, b, sc in field_list:
                    rb = _rotate_box(b, angle, cx, cy)
                    bw = (f.box[2] - f.box[0]) * registration.scale
                    bh = (f.box[3] - f.box[1]) * registration.scale
                    rcx, rcy = (rb[0] + rb[2]) / 2.0, (rb[1] + rb[3]) / 2.0
                    resized.append(
                        (f, [rcx - bw / 2, rcy - bh / 2, rcx + bw / 2, rcy + bh / 2], sc)
                    )
                field_list = resized
            for field, box, score in field_list:
                row, page_img = process_field(field, box, cache, page_img, page, dpi=300)
                row["anchor_score"] = score
                fields_out.append(row)
            if mode == "rotate-back":
                page_img = _rotate_image(page_img, -angle)
                for row in fields_out:
                    if row.get("page") == page_index + 1 and row.get("box_target"):
                        row["box_target"] = _rotate_box(row["box_target"], -angle, cx, cy)
            deskew_log.append({"page": page_index + 1, "mode": mode, "angle_deg": round(angle, 2)})
            _replace_page_with_image(doc, page_index, Image.fromarray(page_img))

    doc.save(str(output_path), garbage=4, deflate=True)
    doc.close()
    sha_out = hashlib.sha256(output_path.read_bytes()).hexdigest()

    verify = verify_output(input_path, output_path, config, fields_out)

    return {
        "input": input_path.name,
        "output": output_path.name,
        "seed": run_seed,
        "pages": len(pymupdf.open(str(input_path))),
        "deskew": deskew_log,
        "sha256_in": sha_in,
        "sha256_out": sha_out,
        "registration": {
            "inliers": registration.inlier_ratio,
            "scale": registration.scale,
            "angle_deg": registration.angle_deg,
            "method": registration.method,
        },
        "fields": fields_out,
        "verify": verify,
        "warnings": warnings,
    }


def verify_output(
    input_path: Path,
    output_path: Path,
    config: Config,
    fields_out: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify old text removed and compute changed-outside-fields metric."""
    out_doc = pymupdf.open(str(output_path))
    in_doc = pymupdf.open(str(input_path))
    old_removed = True
    changed_outside = 0.0

    for row in fields_out:
        if not row.get("verify", True):
            continue
        page = out_doc[row["page"] - 1]
        old = row.get("old_text", "")
        if old and old in page.get_text():
            old_removed = False
            row["status"] = row.get("status", "") + "-verify-failed"

    # Compute pixel-level change outside field boxes on page 1.
    if len(in_doc) > 0 and len(out_doc) > 0:
        in_img = page_to_numpy(in_doc[0], dpi=150).astype(np.float32)
        out_img = page_to_numpy(out_doc[0], dpi=150).astype(np.float32)
        if in_img.shape == out_img.shape:
            diff = np.abs(in_img - out_img).mean(axis=2)
            mask = np.zeros_like(diff, dtype=bool)
            for row in fields_out:
                if row["page"] != 1:
                    continue
                x0 = int(max(0, pt_to_px(row["box_target"][0], 150)))
                y0 = int(max(0, pt_to_px(row["box_target"][1], 150)))
                x1 = int(min(mask.shape[1], pt_to_px(row["box_target"][2], 150)))
                y1 = int(min(mask.shape[0], pt_to_px(row["box_target"][3], 150)))
                if x1 > x0 and y1 > y0:
                    mask[y0:y1, x0:x1] = True
            outside = diff[~mask]
            if outside.size:
                changed_outside = float(outside.mean()) / 255.0

    out_doc.close()
    in_doc.close()
    return {"old_removed": old_removed, "changed_outside_fields": changed_outside}
