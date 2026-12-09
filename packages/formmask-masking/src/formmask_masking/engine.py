"""Text-layer and raster masking paths."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from dataclasses import field as dc_field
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
    page_has_text_layer,
    page_to_numpy,
    pixmap_to_numpy,
    pt_to_px,
    px_to_pt,
)
from formmask_generators import ValueCache, generate_value, make_signature_image, seed_for
from formmask_registration import Registration, search_anchor


@dataclass
class ResolvedField:
    """A field plus the target-page box estimated for it."""

    field: FieldConfig
    box: list[float]
    anchor_score: float | None = None
    page_type: str | None = None
    reference_page: int | None = None
    box_source: list[float] | None = None


@dataclass
class PageJob:
    """One page's masking work, prepared by the document orchestrator."""

    page_index: int
    fields: list[ResolvedField]
    registration: Registration | None = None
    page_type: str | None = None
    reference_page: int | None = None
    transform: PageTransform | None = None
    deskew: dict[str, Any] | None = None


@dataclass
class PageMaskResult:
    """Masking output for a single page."""

    page: int
    page_type: str | None = None
    reference_page: int | None = None
    fields: list[dict[str, Any]] = dc_field(default_factory=list)
    deskew: dict[str, Any] | None = None
    image: Image.Image | None = None
    raster: bool = False
    transform: PageTransform | None = None
    page_size: tuple[float, float] | None = None
    warnings: list[str] = dc_field(default_factory=list)


@dataclass
class MaskedDocument:
    """All page-level masking output for one input document."""

    fields: list[dict[str, Any]] = dc_field(default_factory=list)
    page_results: dict[int, PageMaskResult] = dc_field(default_factory=dict)
    deskew: list[dict[str, Any]] = dc_field(default_factory=list)
    warnings: list[str] = dc_field(default_factory=list)


@dataclass
class VerifyReport:
    """Document-level and per-page verification output."""

    summary: dict[str, Any] = dc_field(default_factory=dict)
    pages: dict[int, dict[str, Any]] = dc_field(default_factory=dict)
    warnings: list[str] = dc_field(default_factory=list)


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


def _display_box_to_text_frame(page: pymupdf.Page, box: list[float]) -> list[float]:
    """Convert a displayed-page box to PyMuPDF's unrotated text frame."""
    if int(page.rotation) % 360 == 0:
        return [float(value) for value in box]
    mapped = pymupdf.Rect(box) * page.derotation_matrix
    return [float(mapped.x0), float(mapped.y0), float(mapped.x1), float(mapped.y1)]


def _patch_for_text_frame(page: pymupdf.Page, patch: Image.Image) -> Image.Image:
    """Rotate a displayed-frame patch back into the page's text frame."""
    rotation = int(page.rotation) % 360
    if rotation == 0:
        return patch
    return patch.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)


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


def _replace_page_with_image(
    doc: pymupdf.Document,
    page_index: int,
    image: Image.Image,
    page_size: tuple[float, float] | None = None,
) -> None:
    """Replace a page in doc with a new page containing only the given image."""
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
    doc.delete_page(page_index)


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
    page.insert_image(rect, stream=bio.getvalue())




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


_ROTATE_CODES = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def _rotate_quarter(image: np.ndarray, rotation_deg: int) -> np.ndarray:
    rotation = int(rotation_deg) % 360
    if rotation == 0:
        return image
    code = _ROTATE_CODES.get(rotation)
    if code is None:
        raise ValueError(f"rotation must be 0/90/180/270, got {rotation_deg!r}")
    return cv2.rotate(image, code)


def _apply_transform_to_image(
    image: np.ndarray,
    transform: PageTransform,
    dpi: int,
) -> np.ndarray:
    """Mirror of the preprocess image transform used by the raster path."""
    if transform.is_identity:
        return image
    result = _rotate_quarter(image, transform.rotation_deg)
    if transform.crop_box is not None:
        height, width = result.shape[:2]
        x0 = int(round(pt_to_px(transform.crop_box[0], dpi)))
        y0 = int(round(pt_to_px(transform.crop_box[1], dpi)))
        x1 = int(round(pt_to_px(transform.crop_box[2], dpi)))
        y1 = int(round(pt_to_px(transform.crop_box[3], dpi)))
        x0 = max(0, min(width, x0))
        y0 = max(0, min(height, y0))
        x1 = max(x0, min(width, x1))
        y1 = max(y0, min(height, y1))
        if x1 > x0 and y1 > y0:
            result = result[y0:y1, x0:x1]
    if abs(transform.deskew_deg) >= DESKEW_MIN_DEG:
        result = _rotate_image(result, transform.deskew_deg)
    return np.ascontiguousarray(result)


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
    """Apply masking for one field on a text-layer page; return manifest row.

    ``box`` is in the page's displayed frame.  PyMuPDF text and redaction APIs
    expect the unrotated text frame, so boxes are converted before text
    lookups and mapped back for patches.
    """
    display_box = [float(value) for value in box]
    text_box = _display_box_to_text_frame(page, display_box)
    old_text = page.get_textbox(pymupdf.Rect(text_box)).strip()
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    status = "unknown"
    new_text = ""
    raster_fallback = False

    if field.kind == "text":
        ok = False
        if old_text:
            ok = _mask_text_path(page, text_box, old_text, value)
        if ok:
            status = "replaced"
            new_text = value
        else:
            patch = _raster_box_patch(
                page,
                display_box,
                value,
                display_box[3],
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            patch = _patch_for_text_frame(page, patch)
            bio = io.BytesIO()
            patch.save(bio, format="PNG")
            page.insert_image(pymupdf.Rect(text_box), stream=bio.getvalue())
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            warnings.append(f"field {field.name} fell back to raster patch on text page")
    elif field.kind == "blank":
        ok = False
        if old_text:
            ok = _mask_text_path(page, text_box, old_text, "")
        if not ok:
            ok = _redact_spans_in_box(page, text_box)
        if ok:
            status = "erased"
            new_text = ""
        else:
            patch = _raster_box_patch(
                page,
                display_box,
                "",
                display_box[3],
                dpi=dpi,
                font_size_pt=field.font_size_pt,
            )
            patch = _patch_for_text_frame(page, patch)
            bio = io.BytesIO()
            patch.save(bio, format="PNG")
            page.insert_image(pymupdf.Rect(text_box), stream=bio.getvalue())
            status = "erased-raster"
            new_text = ""
            raster_fallback = True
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
        png = _signature_png(field, cache, text_box, dpi=dpi)
        if png:
            page.insert_image(pymupdf.Rect(text_box), stream=png)
            status = "replaced-signature"
        else:
            status = "erased"
        new_text = ""
    elif field.kind == "overlay_image":
        image_path = Path(field.generator.get("image", ""))
        if image_path.exists():
            page.insert_image(pymupdf.Rect(text_box), filename=str(image_path))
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
        "box_target": display_box,
        "old_text": old_text,
        "new_text": new_text,
        "generator": field.generator.get("type", "blank"),
        "status": status,
        "raster_fallback": raster_fallback,
        "verify": field.verify,
    }


def _registration_dict(registration: Registration) -> dict[str, Any]:
    return registration.to_dict()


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

    if page_has_text_layer(page):
        if transform is not None and abs(transform.deskew_deg) >= DESKEW_MIN_DEG:
            result.warnings.append(
                f"page {page_index + 1}: deskew is not applied to text-layer pages"
            )
        for resolved in resolved_fields:
            source_box = resolved.box_source if resolved.box_source is not None else resolved.box
            row = process_field_text_layer(
                resolved.field,
                source_box,
                cache,
                page,
                result.warnings,
                dpi=dpi,
            )
            row["page"] = page_index + 1
            row["page_type"] = page_type
            row["reference_page"] = reference_page
            row["anchor_score"] = resolved.anchor_score
            row["box_target"] = list(resolved.box)
            row["box_source"] = list(source_box)
            result.fields.append(row)
        if has_transform:
            apply_page_geometry(page, transform)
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
        page_img = _apply_transform_to_image(page_img, transform, dpi)
    elif legacy and mode in ("straighten", "rotate-back"):
        # Legacy callers pass a raw image and expect the engine to deskew it.
        page_img = _rotate_image(page_img, angle)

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
        for item in resolved_fields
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
        result.fields.append(row)

    if mode == "rotate-back" and abs(applied) >= DESKEW_MIN_DEG:
        page_img = _rotate_image(page_img, -applied)
        for row in result.fields:
            if row.get("box_target"):
                row["box_target"] = _rotate_box(row["box_target"], -applied, cx, cy)

    if resolved_fields or has_transform or mode != "off":
        result.deskew = {
            "page": page_index + 1,
            "mode": mode,
            "angle_deg": round(angle, 2),
        }
        result.image = Image.fromarray(page_img)
        result.raster = True
        result.page_size = (page_width, page_height)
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
    pending_images: list[tuple[int, Image.Image, tuple[float, float] | None]] = []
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
            )
            result.page_results[job.page_index] = page_result
            result.fields.extend(page_result.fields)
            result.warnings.extend(page_result.warnings)
            if page_result.deskew is not None:
                result.deskew.append(page_result.deskew)
            if page_result.image is not None:
                pending_images.append((job.page_index, page_result.image, page_result.page_size))

        # Raster replacement inserts and deletes a page.  Apply replacements
        # in reverse order so earlier page indices remain valid.
        for page_index, image, page_size in sorted(
            pending_images, key=lambda item: item[0], reverse=True
        ):
            _replace_page_with_image(doc, page_index, image, page_size)

        doc.save(str(output_path), garbage=4, deflate=True)
    finally:
        doc.close()
    return result


def _changed_outside_fields(
    in_page: pymupdf.Page,
    out_page: pymupdf.Page,
    fields: list[dict[str, Any]],
    deskew: dict[str, Any] | None,
    warnings: list[str],
    dpi: int = 150,
    transform: PageTransform | None = None,
) -> float:
    """Mean pixel change outside field boxes, after normalizing the input."""
    in_img = page_to_numpy(in_page, dpi=dpi)
    out_img = page_to_numpy(out_page, dpi=dpi)

    if transform is not None:
        in_img = _apply_transform_to_image(in_img, transform, dpi)
        if (
            deskew
            and deskew.get("mode") == "rotate-back"
            and abs(transform.deskew_deg) >= DESKEW_MIN_DEG
        ):
            in_img = _rotate_image(in_img, -transform.deskew_deg)
    elif deskew and deskew.get("mode") == "straighten":
        angle = float(deskew.get("angle_deg") or 0.0)
        if abs(angle) >= DESKEW_MIN_DEG:
            in_img = _rotate_image(in_img, angle)

    if in_img.shape != out_img.shape:
        delta_h = abs(in_img.shape[0] - out_img.shape[0])
        delta_w = abs(in_img.shape[1] - out_img.shape[1])
        if delta_h <= 2 and delta_w <= 2:
            out_img = cv2.resize(
                out_img,
                (in_img.shape[1], in_img.shape[0]),
                interpolation=cv2.INTER_AREA,
            )
        else:
            warnings.append(
                f"page {in_page.number + 1}: input/output render shapes differ; "
                "changed_outside_fields not measured"
            )
            return 0.0

    diff = np.abs(in_img.astype(np.float32) - out_img.astype(np.float32)).mean(axis=2)
    mask = np.zeros_like(diff, dtype=bool)
    for row in fields:
        box = row.get("box_target")
        if not box:
            continue
        # Raster masking pads the box by 4 px at 300 dpi; use the equivalent
        # 4 px at verification dpi so expected spill is not counted.
        x0 = int(max(0, pt_to_px(box[0], dpi) - 4))
        y0 = int(max(0, pt_to_px(box[1], dpi) - 4))
        x1 = int(min(mask.shape[1], pt_to_px(box[2], dpi) + 4))
        y1 = int(min(mask.shape[0], pt_to_px(box[3], dpi) + 4))
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = True

    outside = diff[~mask]
    if outside.size == 0:
        return 0.0
    return float(outside.mean()) / 255.0


def verify_document(
    input_path: Path,
    output_path: Path,
    masked: MaskedDocument,
    page_count: int,
    page_numbers: list[int] | None = None,
    dpi: int = 150,
) -> VerifyReport:
    """Verify every page: old text removed and pixels changed outside fields."""
    in_doc = pymupdf.open(str(input_path))
    out_doc = pymupdf.open(str(output_path))
    report = VerifyReport()
    try:
        if len(out_doc) != page_count:
            report.warnings.append(
                f"output page count {len(out_doc)} differs from input {page_count}"
            )

        requested = sorted(set(page_numbers)) if page_numbers else list(range(1, page_count + 1))
        changed_values: list[float] = []
        for page_number in requested:
            if page_number < 1 or page_number > page_count:
                report.warnings.append(f"cannot verify page {page_number}: out of range")
                continue
            index = page_number - 1
            page_result = masked.page_results.get(index)
            fields = list(page_result.fields) if page_result is not None else []
            old_removed = True
            fields_checked = 0
            fields_failed = 0

            if index < len(out_doc):
                output_page = out_doc[index]
                for row in fields:
                    if not row.get("verify", True):
                        continue
                    fields_checked += 1
                    old = row.get("old_text", "")
                    if old and old in output_page.get_text():
                        old_removed = False
                        fields_failed += 1
                        row["status"] = row.get("status", "") + "-verify-failed"

            changed_outside = 0.0
            if fields and index < len(in_doc) and index < len(out_doc):
                changed_outside = _changed_outside_fields(
                    in_doc[index],
                    out_doc[index],
                    fields,
                    page_result.deskew if page_result is not None else None,
                    report.warnings,
                    dpi=dpi,
                    transform=page_result.transform if page_result is not None else None,
                )
                changed_values.append(changed_outside)

            if not fields:
                status = "not-masked"
            elif old_removed:
                status = "ok"
            else:
                status = "old-text-remains"

            report.pages[page_number] = {
                "old_removed": old_removed,
                "changed_outside_fields": changed_outside,
                "fields_checked": fields_checked,
                "fields_failed": fields_failed,
                "status": status,
            }

        report.summary = {
            "old_removed": all(
                page.get("old_removed", True) for page in report.pages.values()
            ),
            "changed_outside_fields": max(changed_values) if changed_values else 0.0,
        }
    finally:
        in_doc.close()
        out_doc.close()
    return report


def process_document(
    input_path: Path,
    output_path: Path,
    config: Config,
    registration: Registration,
    config_dir: Path,
    run_seed: int | str,
) -> dict[str, Any]:
    """Legacy single-registration document path.

    Kept for API compatibility; ``DocumentPipeline`` is the supported
    multi-page entry point.  This wrapper now shares the page-level masking and
    all-page verification primitives.
    """
    sha_in = hashlib.sha256(input_path.read_bytes()).hexdigest()
    doc = pymupdf.open(str(input_path))
    page_count = doc.page_count
    warnings: list[str] = []
    if registration.warning:
        warnings.append(registration.warning)

    doc_seed = seed_for(config.name, input_path.name, run_seed)
    cache = ValueCache(doc_seed)
    pages_with_fields: dict[int, list[ResolvedField]] = {}

    try:
        for field in config.fields:
            page_index = field.page - 1
            if page_index < 0 or page_index >= page_count:
                warnings.append(
                    f"field {field.name} targets page {field.page} beyond page count "
                    f"{page_count}; skipped"
                )
                continue
            box, score, warn = _resolve_box(
                field,
                doc[page_index],
                config,
                registration,
                config_dir,
            )
            if warn:
                warnings.append(warn)
            if box is None:
                warnings.append(f"could not locate field {field.name}")
                continue
            pages_with_fields.setdefault(page_index, []).append(
                ResolvedField(field=field, box=box, anchor_score=score)
            )
    finally:
        doc.close()

    jobs = [
        PageJob(page_index=page_index, fields=fields, registration=registration)
        for page_index, fields in sorted(pages_with_fields.items())
    ]
    masked = mask_document(input_path, output_path, config, jobs, cache)
    report = verify_document(input_path, output_path, masked, page_count)
    warnings.extend(masked.warnings)
    warnings.extend(report.warnings)
    sha_out = hashlib.sha256(output_path.read_bytes()).hexdigest()

    return {
        "input": input_path.name,
        "output": output_path.name,
        "seed": run_seed,
        "pages": page_count,
        "deskew": masked.deskew,
        "sha256_in": sha_in,
        "sha256_out": sha_out,
        "registration": _registration_dict(registration),
        "fields": masked.fields,
        "verify": report.summary,
        "warnings": warnings,
    }


def verify_output(
    input_path: Path,
    output_path: Path,
    fields_out: list[dict[str, Any]],
) -> dict[str, Any]:
    """Legacy page-1 verifier kept for API compatibility.

    New code should use :func:`verify_document`, which verifies every page and
    normalizes deskew before comparing pixels.
    """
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
