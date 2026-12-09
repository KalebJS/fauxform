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
from formmask_masking.geometry import thin_rule_lines as _thin_rule_lines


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
        x = pt_to_px(box_pt[0], dpi)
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
        dpi=dpi,
        font_size_pt=font_size_pt,
    )
    return Image.fromarray(patch)
