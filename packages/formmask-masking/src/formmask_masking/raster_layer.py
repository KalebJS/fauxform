"""Raster patch helpers: render, inpaint, draw and composite."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from formmask_core.render import pixmap_to_numpy, pt_to_px
from formmask_generators import make_signature_image
from formmask_masking.geometry import INK_DELTA, estimate_paper_gray
from formmask_masking.geometry import thin_rule_lines as _thin_rule_lines

_FILLED_INK_COVERAGE = 0.85
"""Ink fraction above which a field is a filled block, not text."""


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


def _expand_runs(mask: np.ndarray, radius: int) -> np.ndarray:
    """Return ``mask`` dilated by ``radius`` samples on each side."""
    if radius <= 0 or not np.any(mask):
        return mask
    kernel = np.ones(2 * radius + 1, dtype=np.int64)
    return np.convolve(mask.astype(np.int64), kernel, mode="same") > 0


def _clean_rule_ink(ink: np.ndarray, dpi: int) -> np.ndarray:
    """Return ``ink`` with thin high-coverage rows and columns removed.

    Form rules and border ticks are thin in one dimension but can span most of
    the field box.  They must not count as glyph ink when the replacement font
    size or baseline is measured.  The detected runs are widened slightly to
    include antialiased edges.
    """
    max_rule_px = max(2, int(round(3.0 * dpi / 72.0)))
    rule_rows = _expand_runs(_thin_rule_lines(ink.mean(axis=1), 0.55, max_rule_px), 2)
    rule_columns = _expand_runs(_thin_rule_lines(ink.mean(axis=0), 0.55, max_rule_px), 1)
    cleaned = ink.copy()
    cleaned[rule_rows, :] = False
    cleaned[:, rule_columns] = False
    return cleaned


def _glyph_row_bounds(ink: np.ndarray, dpi: int) -> tuple[int, int] | None:
    """Return the first and last rows that contain glyph-like ink.

    Thin rules are removed first.  Antialiased edges of a border tick can
    survive as low-coverage columns, so leading and trailing rows that are far
    sparser than the densest row are trimmed as well.  If rule cleanup removes
    every pixel (for example a single narrow glyph), the raw mask is used.
    """
    cleaned = _clean_rule_ink(ink, dpi)
    if not np.any(cleaned):
        cleaned = ink
    row_has_ink = np.any(cleaned, axis=1)
    if not np.any(row_has_ink):
        return None
    coverage = cleaned.mean(axis=1)
    peak = float(coverage.max())
    floor = 0.1 * peak if peak > 0.0 else 0.0
    rows = np.where(row_has_ink)[0]
    top, bottom = int(rows[0]), int(rows[-1])
    while top <= bottom and coverage[top] < floor:
        top += 1
    while bottom >= top and coverage[bottom] < floor:
        bottom -= 1
    if top > bottom:
        return None
    return top, bottom


def _measure_ink_height(
    gray: np.ndarray,
    box_px: list[int],
    paper: int | None = None,
    dpi: int = 300,
) -> float:
    """Return glyph bounding-box height in pixels inside ``box_px``.

    Rule rows and columns, and sparse leading/trailing rule remnants, are
    ignored.
    """
    x0, y0, x1, y1 = box_px
    roi = gray[y0:y1, x0:x1]
    if roi.size == 0:
        return float(y1 - y0) * 0.62
    if paper is None:
        paper = estimate_paper_gray(gray, (x0, y0, x1, y1))
    ink = np.abs(roi.astype(np.int16) - int(paper)) > INK_DELTA
    if float(ink.mean()) >= _FILLED_INK_COVERAGE:
        # A filled block (sticker, stamp) has no glyph structure to measure.
        return float(y1 - y0) * 0.62
    bounds = _glyph_row_bounds(ink, dpi)
    if bounds is None:
        return float(y1 - y0) * 0.62
    top, bottom = bounds
    return float(bottom - top + 1)


def _ink_bottom_px(
    gray: np.ndarray,
    box_px: list[int],
    paper: int | None = None,
    dpi: int = 300,
) -> int | None:
    """Return y coordinate of the bottom-most original ink row inside ``box_px``.

    Rule rows and columns are ignored, so a vertical rule that extends below
    the text cannot drag the replacement baseline down.  Returns ``None`` if
    the box contains no ink.
    """
    x0, y0, x1, y1 = box_px
    roi = gray[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    if paper is None:
        paper = estimate_paper_gray(gray, (x0, y0, x1, y1))
    ink = np.abs(roi.astype(np.int16) - int(paper)) > INK_DELTA
    if float(ink.mean()) >= _FILLED_INK_COVERAGE:
        # No glyph baseline exists inside a filled block.
        return None
    bounds = _glyph_row_bounds(ink, dpi)
    if bounds is None:
        return None
    return int(y0 + bounds[1])


def _paper_rgb(
    img: np.ndarray,
    gray: np.ndarray,
    box_px: list[int] | tuple[int, int, int, int],
    paper: int,
) -> tuple[int, int, int]:
    """Return the median paper color outside ``box_px``."""
    x0, y0, x1, y1 = (int(value) for value in box_px)
    height, width = gray.shape[:2]
    x0 = max(0, min(width, x0))
    x1 = max(0, min(width, x1))
    y0 = max(0, min(height, y0))
    y1 = max(0, min(height, y1))
    outside = np.ones(gray.shape, dtype=bool)
    outside[y0:y1, x0:x1] = False
    near_paper = np.abs(gray.astype(np.int16) - int(paper)) <= 12
    sample = img[outside & near_paper]
    if sample.size < 3 * 64:
        sample = img[outside]
    if sample.size == 0:
        sample = img.reshape(-1, 3)
    median = np.median(sample, axis=0)
    return tuple(int(round(float(value))) for value in median)  # type: ignore[return-value]


def _insert_patch_image(
    page: pymupdf.Page,
    display_box: list[float],
    text_box: list[float],
    text: str,
    dpi: int,
    font_size_pt: float | None,
    baseline_pt: float | None = None,
) -> None:
    patch = _raster_box_patch(
        page,
        display_box,
        text,
        dpi=dpi,
        font_size_pt=font_size_pt,
        baseline_pt=baseline_pt,
    )
    patch = _patch_for_text_frame(page, patch)
    bio = io.BytesIO()
    patch.save(bio, format="PNG")
    page.insert_image(pymupdf.Rect(text_box), stream=bio.getvalue())


def _raster_inpaint_and_draw(
    page_img: np.ndarray,
    box_pt: list[float],
    text: str,
    dpi: int = 300,
    font_size_pt: float | None = None,
    baseline_pt: float | None = None,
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
    # A field box can be mostly ink (dark sticker, filled stamp).  Estimating
    # paper from inside the box would then report ink as paper and the mask
    # would find nothing, so use the page around the box instead.  Ink is any
    # pixel far from paper in either direction, which also catches light text
    # on a dark background.
    paper = estimate_paper_gray(gray, (x0, y0, x1, y1))
    ink = np.abs(roi.astype(np.int16) - int(paper)) > INK_DELTA

    # Drop thin high-coverage rows and columns (rules), but keep filled
    # signature/stamp blocks so they are inpainted rather than silently
    # surviving.  A full-page background image otherwise makes the patch erase
    # column borders that pass through the field.
    ink_clean = _clean_rule_ink(ink, dpi)

    # Measure the original ink baseline before erasing.  Use the same rule
    # cleanup so a border tick cannot drag the baseline down.
    ink_bottom_px = _ink_bottom_px(gray, [x0, y0, x1, y1], paper=paper, dpi=dpi)
    box_h_px = pt_to_px(box_pt[3] - box_pt[1], dpi)
    if ink_bottom_px is None:
        ink_bottom_px = int(pt_to_px(box_pt[3], dpi) - 0.18 * box_h_px)

    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.dilate(ink_clean.astype(np.uint8) * 255, kernel, iterations=1)

    roi_color = img[y0:y1, x0:x1]
    if float(ink_clean.mean()) >= _FILLED_INK_COVERAGE:
        # Inpainting needs known pixels.  A box that is almost entirely ink
        # (a solid sticker or filled block) is replaced with page paper.
        roi_color[:] = _paper_rgb(img, gray, (x0, y0, x1, y1), paper)
    else:
        inpainted = cv2.inpaint(roi_color, mask, 3, cv2.INPAINT_TELEA)
        img[y0:y1, x0:x1] = inpainted

    # Draw replacement text.
    if text:
        pil = Image.fromarray(img)
        draw = ImageDraw.Draw(pil)
        if font_size_pt is not None:
            font_px = font_size_pt * dpi / 72.0
        else:
            h_ink = _measure_ink_height(gray, [x0, y0, x1, y1], paper=paper, dpi=dpi)
            # Clamp the measured ink height to survive a bad measurement.
            lo = 0.6 * box_h_px * 0.62
            hi = 1.4 * box_h_px * 0.62
            h_ink = max(lo, min(hi, h_ink))
            # Helvetica/Arial cap height ≈ 0.72 em.
            font_px = h_ink / 0.72
        font_size = max(8, int(round(font_px)))
        original_size = font_size
        max_width_px = pt_to_px(box_pt[2] - box_pt[0], dpi) - 2
        font = _pil_font(font_size)
        if max_width_px > 0:
            text_width = draw.textlength(text, font=font)
            if text_width > max_width_px:
                fitted = int(round(font_size * max_width_px / text_width))
                # Keep the original type scale within 10%; an overhang is
                # preferable to a visibly smaller replacement.
                font_size = max(6, int(round(0.9 * original_size)), fitted)
                font = _pil_font(font_size)
        x = pt_to_px(box_pt[0], dpi)
        if baseline_pt is not None:
            y = pt_to_px(baseline_pt, dpi)
        else:
            # Place the text so its glyph bounding-box bottom sits at the
            # measured original ink bottom, accounting for descenders.
            bbox = draw.textbbox((0, 0), text, font=font, anchor="ls")
            y = ink_bottom_px - bbox[3]
        draw.text((x, y), text, fill=(0, 0, 0), font=font, anchor="ls")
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
    doc_seed = getattr(cache, "doc_seed", field.name)
    entity = str(gen.get("key") or "").strip()
    seed = (
        f"{doc_seed}|entity|{entity}|signature"
        if entity
        else f"{doc_seed}:{field.name}"
    )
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
    base = Image.fromarray(img).convert("RGBA")
    sig = Image.open(io.BytesIO(png)).convert("RGBA").resize((bw, bh), Image.Resampling.LANCZOS)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(sig, (x0, y0), sig)
    return np.array(Image.alpha_composite(base, layer).convert("RGB"))


def _raster_box_patch(
    page: pymupdf.Page,
    box: list[float],
    text: str,
    dpi: int = 300,
    font_size_pt: float | None = None,
    baseline_pt: float | None = None,
) -> Image.Image:
    """Render only ``box``, erase existing ink, draw ``text``, and return a PIL image."""
    rect = pymupdf.Rect(box) & page.rect
    if rect.is_empty:
        return Image.new("RGB", (1, 1), "white")
    # Render a margin around the box so paper can be estimated from the page
    # rather than from a box that may be almost entirely ink.  Crop the
    # processed patch back to the field box before returning.
    margin = max(6.0, min(24.0, 0.08 * min(rect.width, rect.height)))
    expanded = pymupdf.Rect(
        rect.x0 - margin,
        rect.y0 - margin,
        rect.x1 + margin,
        rect.y1 + margin,
    ) & page.rect
    matrix = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    pix = page.get_pixmap(matrix=matrix, clip=expanded)
    patch = pixmap_to_numpy(pix)
    # The patch is clipped to the page, so express the field box in patch
    # points.  Keep the real dpi: font_size_pt is a PDF point size and must be
    # scaled to patch pixels, not treated as pixels at the render resolution.
    local_box = [
        float(rect.x0 - expanded.x0),
        float(rect.y0 - expanded.y0),
        float(rect.x1 - expanded.x0),
        float(rect.y1 - expanded.y0),
    ]
    local_baseline = baseline_pt - expanded.y0 if baseline_pt is not None else None
    patch = _raster_inpaint_and_draw(
        patch,
        local_box,
        text,
        dpi=dpi,
        font_size_pt=font_size_pt,
        baseline_pt=local_baseline,
    )
    cx0 = max(0, int(round(pt_to_px(local_box[0], dpi))))
    cy0 = max(0, int(round(pt_to_px(local_box[1], dpi))))
    cx1 = min(patch.shape[1], int(round(pt_to_px(local_box[2], dpi))))
    cy1 = min(patch.shape[0], int(round(pt_to_px(local_box[3], dpi))))
    if cx1 > cx0 and cy1 > cy0:
        patch = patch[cy0:cy1, cx0:cx1]
    return Image.fromarray(patch)
