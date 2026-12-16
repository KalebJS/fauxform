"""Per-field masking for text-layer and raster pages."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

from fauxform_core.config import FieldConfig
from fauxform_core.render import box_intersects_image, page_has_text_layer, pt_to_px
from fauxform_generators import ValueCache, generate_value
from fauxform_masking.geometry import (
    box_has_page_area as _box_has_page_area,
)
from fauxform_masking.geometry import (
    box_is_degenerate as _box_is_degenerate,
)
from fauxform_masking.geometry import (
    display_box_to_text_frame as _display_box_to_text_frame,
)
from fauxform_masking.geometry import (
    widgets_in_box as _widgets_in_box,
)
from fauxform_masking.raster_layer import (
    _composite_png,
    _fill_black_box_image,
    _image_file_for_text_frame,
    _insert_patch_image,
    _paste_overlay_image,
    _png_bytes_for_text_frame,
    _png_ink_fraction,
    _raster_inpaint_and_draw,
    _signature_png,
)
from fauxform_masking.text_layer import (
    ValueChar,
    _chars_in_box,
    _chars_text,
    _mask_chars,
    _redact_region_bands,
    _span_font_size,
)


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


def _fallback_font_size(field: FieldConfig, chars: list[ValueChar]) -> float | None:
    """Use the configured override, else the original span size."""
    if field.font_size_pt is not None:
        return float(field.font_size_pt)
    return _span_font_size(chars)


def _display_baseline(page: pymupdf.Page, chars: list[ValueChar]) -> float | None:
    """Return the first selected glyph's baseline in the displayed frame."""
    if not chars:
        return None
    origin = pymupdf.Point(chars[0].origin) * page.rotation_matrix
    return float(origin.y)


def _fallback_warning(field_name: str, chars: list[ValueChar]) -> str:
    reason = "no extractable text in box" if not chars else "text insertion failed"
    return f"field {field_name} fell back to raster patch on text page ({reason})"


def _raster_font_size(
    field: FieldConfig,
    reference_font_size_pt: float | None,
) -> float | None:
    """Return the raster replacement size, preferring an explicit override."""
    if field.font_size_pt is not None:
        return float(field.font_size_pt)
    if reference_font_size_pt is not None:
        return float(reference_font_size_pt)
    return None


def _draw_black_bar_text(page: pymupdf.Page, text_box: list[float]) -> bool:
    """Draw the visible bar on a text-layer page in its unrotated text frame.

    The caller has already rejected degenerate or off-page display boxes.
    PyMuPDF clips drawing to the page, so intersecting with ``page.rect`` here
    would be wrong on a rotated page (its width/height are swapped).
    """
    rect = pymupdf.Rect(text_box)
    if rect.width <= 0.01 or rect.height <= 0.01:
        return False
    page.draw_rect(rect, color=None, fill=(0, 0, 0), overlay=True)
    return True


def process_field(
    field: FieldConfig,
    box: list[float],
    cache: ValueCache,
    page_img: np.ndarray | None,
    page: pymupdf.Page,
    dpi: int = 300,
    reference_font_size_pt: float | None = None,
    reference_baseline_pt: float | None = None,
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
            "redaction_style": field.redaction_style,
            "source": field.source,
            "pii_type": field.pii_type,
            "confidence": field.confidence,
            "image_backed": True,
            "visible_patch": False,
            "old_widget_values": [],
            "font_size_pt": None,
            "baseline_pt": None,
            "draw_x_pt": None,
            "replacement_ink_fraction": None,
        }

    if _box_is_degenerate(box):
        row = base_row()
        row["status"] = "degenerate-box"
        return row, page_img
    if not _box_has_image_area(box, page_img, dpi):
        row = base_row()
        row["status"] = "outside-page"
        return row, page_img

    text_box = _display_box_to_text_frame(page, box)
    chars = _chars_in_box(page, text_box) if page_has_text_layer(page) else []
    old_text = _chars_text(chars).strip()
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    font_size_pt = _raster_font_size(field, reference_font_size_pt)
    baseline_pt = reference_baseline_pt
    style: dict[str, float] = {}
    replacement_ink_fraction: float | None = None
    status = "unknown"
    visible_patch = True

    if field.kind == "blank":
        ok = _mask_chars(page, chars, "", box=text_box)
        if ok:
            status = "erased"
        else:
            page_img = _raster_inpaint_and_draw(page_img, box, "", dpi=dpi)
            status = "erased-raster"
        new_text = ""
    elif field.kind == "text":
        ok = _mask_chars(page, chars, value, box=text_box)
        if ok:
            status = "replaced"
            new_text = value
        else:
            page_img = _raster_inpaint_and_draw(
                page_img,
                box,
                value,
                dpi=dpi,
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
                style_out=style,
            )
            status = "replaced-raster"
            new_text = value
    elif field.kind == "region":
        page_img = _raster_inpaint_and_draw(page_img, box, "", dpi=dpi)
        png = (
            None
            if field.redaction_style == "bar"
            else _signature_png(field, cache, box, dpi=dpi)
        )
        if png:
            replacement_ink_fraction = _png_ink_fraction(png, box, dpi=dpi)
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

    if field.redaction_style == "bar" and field.kind in ("region", "blank"):
        page_img = _fill_black_box_image(page_img, box, dpi)
        visible_patch = True
        replacement_ink_fraction = None

    row = base_row()
    row.update(
        {
            "old_text": old_text,
            "new_text": new_text,
            "status": status,
            "visible_patch": visible_patch,
            "replacement_ink_fraction": replacement_ink_fraction,
        }
    )
    if style:
        row["font_size_pt"] = style.get("font_size_pt")
        row["baseline_pt"] = style.get("baseline_pt")
        row["draw_x_pt"] = style.get("draw_x_pt")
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
            "redaction_style": field.redaction_style,
            "source": field.source,
            "pii_type": field.pii_type,
            "confidence": field.confidence,
            "image_backed": image_backed,
            "visible_patch": False,
            "old_widget_values": [],
            "font_size_pt": None,
            "baseline_pt": None,
            "draw_x_pt": None,
            "replacement_ink_fraction": None,
        }

    if _box_is_degenerate(display_box):
        row = base_row()
        row["status"] = "degenerate-box"
        return row
    if not _box_has_page_area(display_box, page):
        row = base_row()
        row["status"] = "outside-page"
        return row

    chars = _chars_in_box(page, text_box)
    old_text = _chars_text(chars).strip()
    widget_values = _remove_widgets_in_box(page, text_box)
    value = generate_value(field.name, field.generator, cache, old_text=old_text)
    font_size_pt = _fallback_font_size(field, chars)
    baseline_pt = _display_baseline(page, chars)
    status = "unknown"
    new_text = ""
    raster_fallback = False
    visible_patch = False
    style: dict[str, float] = {}
    replacement_ink_fraction: float | None = None

    if field.kind == "text":
        ok = _mask_chars(
            page,
            chars,
            value,
            box=text_box,
            render_mode=3 if image_backed else 0,
        )
        if image_backed:
            _insert_patch_image(
                page,
                display_box,
                text_box,
                value,
                dpi=dpi,
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
                style_out=style,
            )
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            visible_patch = True
        elif ok:
            status = "replaced"
            new_text = value
        else:
            _insert_patch_image(
                page,
                display_box,
                text_box,
                value,
                dpi=dpi,
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
                style_out=style,
            )
            status = "replaced-raster"
            new_text = value
            raster_fallback = True
            visible_patch = True
            warnings.append(_fallback_warning(field.name, chars))
    elif field.kind == "blank":
        ok = _mask_chars(page, chars, "", box=text_box)
        if image_backed:
            _insert_patch_image(
                page,
                display_box,
                text_box,
                "",
                dpi=dpi,
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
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
                font_size_pt=font_size_pt,
                baseline_pt=baseline_pt,
            )
            status = "erased-raster"
            new_text = ""
            raster_fallback = True
            visible_patch = True
            warnings.append(_fallback_warning(field.name, chars))
    elif field.kind == "region":
        _redact_region_bands(
            page,
            text_box,
            field.erase_graphics,
            dpi=dpi,
            font_size_pt=field.font_size_pt,
            render_box=display_box,
        )
        png = (
            None
            if field.redaction_style == "bar"
            else _signature_png(field, cache, display_box, dpi=dpi)
        )
        if png:
            replacement_ink_fraction = _png_ink_fraction(png, display_box, dpi=dpi)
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
            _mask_chars(page, chars, "", box=text_box)
            if image_backed:
                _insert_patch_image(
                    page,
                    display_box,
                    text_box,
                    "",
                    dpi=dpi,
                    font_size_pt=font_size_pt,
                    baseline_pt=baseline_pt,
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

    if field.redaction_style == "bar" and field.kind in ("region", "blank"):
        if _draw_black_bar_text(page, text_box):
            visible_patch = True
        replacement_ink_fraction = None

    row = base_row()
    row.update(
        {
            "old_text": old_text,
            "new_text": new_text,
            "status": status,
            "raster_fallback": raster_fallback,
            "visible_patch": visible_patch,
            "old_widget_values": widget_values,
            "replacement_ink_fraction": replacement_ink_fraction,
        }
    )
    if style:
        row["font_size_pt"] = style.get("font_size_pt")
        row["baseline_pt"] = style.get("baseline_pt")
        row["draw_x_pt"] = style.get("draw_x_pt")
    return row
