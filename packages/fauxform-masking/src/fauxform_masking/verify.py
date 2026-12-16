"""Output verification: old text, widgets and visible field ink."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw

from fauxform_core import DESKEW_MIN_DEG, PageTransform
from fauxform_core.render import (
    box_intersects_image,
    page_is_image_backed,
    page_to_numpy,
    pt_to_px,
)
from fauxform_preprocess import apply_transform_to_image, rotate_about_center

from .geometry import (
    INK_DELTA,
    box_has_page_area,
    box_is_degenerate,
    display_box_to_text_frame,
    estimate_paper_gray,
    thin_rule_lines,
    widgets_in_box,
)
from .models import MaskedDocument, VerifyReport
from .raster_layer import _long_rule_mask, _pil_font
from .sanitize import document_leaks


def _normalized_page_images(
    in_page: pymupdf.Page,
    out_page: pymupdf.Page,
    deskew: dict[str, Any] | None,
    warnings: list[str],
    dpi: int,
    transform: PageTransform | None = None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Render input/output pages in the same normalized frame."""
    in_img = page_to_numpy(in_page, dpi=dpi)
    out_img = page_to_numpy(out_page, dpi=dpi)

    if transform is not None:
        in_img = apply_transform_to_image(in_img, transform, dpi)
        if (
            deskew
            and deskew.get("mode") == "rotate-back"
            and abs(transform.deskew_deg) >= DESKEW_MIN_DEG
        ):
            in_img = rotate_about_center(in_img, -transform.deskew_deg)
    elif deskew and deskew.get("mode") == "straighten":
        angle = float(deskew.get("angle_deg") or 0.0)
        if abs(angle) >= DESKEW_MIN_DEG:
            in_img = rotate_about_center(in_img, angle)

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
                "pixel verification not measured"
            )
            return None
    return in_img, out_img


def _clip_box_px(
    box: list[float],
    width: int,
    height: int,
    dpi: int,
    pad: int = 0,
) -> tuple[int, int, int, int] | None:
    if len(box) != 4:
        return None
    x0 = int(max(0, pt_to_px(float(box[0]), dpi) - pad))
    y0 = int(max(0, pt_to_px(float(box[1]), dpi) - pad))
    x1 = int(min(width, pt_to_px(float(box[2]), dpi) + pad))
    y1 = int(min(height, pt_to_px(float(box[3]), dpi) + pad))
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def _old_ink_changed_fraction(
    in_img: np.ndarray,
    out_img: np.ndarray,
    box: list[float],
    dpi: int,
) -> float | None:
    """Return the fraction of old visible ink pixels that changed.

    Rule rows are ignored, matching the raster ink-mask logic.  ``None`` means
    the box had no measurable ink, so there is nothing to compare.
    """
    height, width = in_img.shape[:2]
    clip = _clip_box_px(box, width, height, dpi)
    if clip is None:
        return None
    x0, y0, x1, y1 = clip
    in_clip = in_img[y0:y1, x0:x1]
    out_clip = out_img[y0:y1, x0:x1]
    if in_clip.size == 0 or out_clip.shape != in_clip.shape:
        return None
    gray = cv2.cvtColor(in_clip, cv2.COLOR_RGB2GRAY)
    full_gray = cv2.cvtColor(in_img, cv2.COLOR_RGB2GRAY)
    paper = estimate_paper_gray(full_gray, (x0, y0, x1, y1))
    ink = np.abs(gray.astype(np.int16) - int(paper)) > INK_DELTA
    if ink.size == 0:
        return None
    row_coverage = ink.mean(axis=1)
    max_rule_px = max(2, int(round(3.0 * dpi / 72.0)))
    rule_rows = thin_rule_lines(row_coverage, 0.75, max_rule_px)
    # A filled signature/stamp can cover most rows; only drop sparse rule rows.
    if rule_rows.mean() <= 0.2:
        ink[rule_rows, :] = False
    rule_columns = thin_rule_lines(ink.mean(axis=0), 0.75, max_rule_px)
    if rule_columns.mean() <= 0.2:
        ink[:, rule_columns] = False
    if ink.mean() < 0.001:
        return None
    diff = np.abs(in_clip.astype(np.int16) - out_clip.astype(np.int16)).max(axis=2)
    changed = diff > 12
    return float(changed[ink].mean())


def _replacement_text_mask(
    box: list[float],
    text: str,
    font_size_pt: float | None,
    baseline_pt: float | None,
    draw_x_pt: float | None,
    width: int,
    height: int,
    dpi: int,
) -> np.ndarray | None:
    """Render the replacement text into a page-sized mask."""
    if (
        not text
        or font_size_pt is None
        or baseline_pt is None
        or font_size_pt <= 0.0
    ):
        return None
    image = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(image)
    font = _pil_font(max(1, int(round(float(font_size_pt) * dpi / 72.0))))
    x = pt_to_px(float(draw_x_pt if draw_x_pt is not None else box[0]), dpi)
    y = pt_to_px(float(baseline_pt), dpi)
    draw.text((x, y), text, fill=255, font=font, anchor="ls")
    mask = np.array(image) > 0
    return cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0


def _residual_old_ink_fraction(
    in_img: np.ndarray,
    out_img: np.ndarray,
    box: list[float],
    dpi: int,
    text: str,
    font_size_pt: float | None,
    baseline_pt: float | None,
    draw_x_pt: float | None = None,
) -> float | None:
    """Return the fraction of old-ink pixels still inked outside the new text.

    The old ink is what the field held before masking.  The replacement text
    mask is re-rendered from the style recorded while masking, so pixels the
    new value legitimately covers are ignored.  Any meaningful residue means
    the inpaint missed glyph rows and the old value is still visible.
    """
    height, width = in_img.shape[:2]
    clip = _clip_box_px(box, width, height, dpi)
    if clip is None:
        return None
    x0, y0, x1, y1 = clip
    in_clip = in_img[y0:y1, x0:x1]
    out_clip = out_img[y0:y1, x0:x1]
    if in_clip.size == 0 or out_clip.shape != in_clip.shape:
        return None
    full_gray = cv2.cvtColor(in_img, cv2.COLOR_RGB2GRAY)
    paper = estimate_paper_gray(full_gray, (x0, y0, x1, y1))
    gray = cv2.cvtColor(in_clip, cv2.COLOR_RGB2GRAY)
    old_ink = np.abs(gray.astype(np.int16) - int(paper)) > INK_DELTA
    if float(old_ink.mean()) < 0.002:
        return None
    rules = _long_rule_mask(old_ink, dpi, span_ratio=0.7)
    mask = _replacement_text_mask(
        box,
        text,
        font_size_pt,
        baseline_pt,
        draw_x_pt,
        width,
        height,
        dpi,
    )
    if mask is None:
        return None
    residual = old_ink & ~rules & ~mask[y0:y1, x0:x1]
    if int(residual.sum()) < 8:
        return 0.0
    out_gray = cv2.cvtColor(out_clip, cv2.COLOR_RGB2GRAY)
    out_ink = np.abs(out_gray.astype(np.int16) - int(paper)) > INK_DELTA
    return float((out_ink & residual).sum()) / float(residual.sum())


def _box_ink_fraction(
    img: np.ndarray,
    box: list[float],
    dpi: int,
    *,
    paper_image: np.ndarray | None = None,
) -> float | None:
    """Return the visible ink fraction inside ``box``.

    ``paper_image`` optionally supplies the frame used to estimate the paper
    level.  Verification passes the input page so a large black bar elsewhere
    on the output page cannot make white paper look like ink.
    """
    height, width = img.shape[:2]
    clip = _clip_box_px(box, width, height, dpi)
    if clip is None:
        return None
    x0, y0, x1, y1 = clip
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    source = img if paper_image is None else paper_image
    if source.shape != img.shape:
        source = img
    full_gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    paper = estimate_paper_gray(full_gray, (x0, y0, x1, y1))
    gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
    ink = np.abs(gray.astype(np.int16) - int(paper)) > INK_DELTA
    return float(ink.mean())


def _region_box_changed_fraction(
    in_img: np.ndarray,
    out_img: np.ndarray,
    box: list[float],
    dpi: int,
) -> float | None:
    """Compare every pixel in a region box when no ink class is measurable.

    A region can be non-uniform without a clear paper/ink split (for example
    two dark tones).  In that case, fall back to the raw change fraction so an
    unchanged field cannot pass just because the ink mask was empty.
    """
    height, width = in_img.shape[:2]
    clip = _clip_box_px(box, width, height, dpi)
    if clip is None:
        return None
    x0, y0, x1, y1 = clip
    in_clip = in_img[y0:y1, x0:x1]
    out_clip = out_img[y0:y1, x0:x1]
    if in_clip.size == 0 or out_clip.shape != in_clip.shape:
        return None
    gray = cv2.cvtColor(in_clip, cv2.COLOR_RGB2GRAY)
    full_gray = cv2.cvtColor(in_img, cv2.COLOR_RGB2GRAY)
    paper = estimate_paper_gray(full_gray, (x0, y0, x1, y1))
    structure = np.abs(gray.astype(np.int16) - int(paper)) > 20
    max_rule_px = max(2, int(round(3.0 * dpi / 72.0)))
    rule_rows = thin_rule_lines(structure.mean(axis=1), 0.75, max_rule_px)
    if rule_rows.mean() <= 0.2:
        structure[rule_rows, :] = False
    rule_columns = thin_rule_lines(structure.mean(axis=0), 0.75, max_rule_px)
    if rule_columns.mean() <= 0.2:
        structure[:, rule_columns] = False
    if structure.mean() < 0.01:
        return None
    diff = np.abs(in_clip.astype(np.int16) - out_clip.astype(np.int16)).max(axis=2)
    return float((diff > 12).mean())


def _needs_visible_ink_check(row: dict[str, Any], image_backed: bool) -> bool:
    if row.get("verify", True) is False:
        return False
    if image_backed:
        return True
    if row.get("kind") in ("blank", "region", "overlay_image"):
        return True
    status = str(row.get("status") or "")
    return bool(
        row.get("visible_patch")
        or row.get("raster_fallback")
        or status.endswith("-raster")
        or status == "replaced-signature"
    )


def _mark_row_verify_failed(row: dict[str, Any], failures: list[str]) -> None:
    status = str(row.get("status") or "")
    if not status.endswith("-verify-failed"):
        row["status"] = status + "-verify-failed"
    existing = row.get("verify_errors")
    row["verify_errors"] = list(existing or []) + failures


def _changed_outside_from_images(
    in_img: np.ndarray,
    out_img: np.ndarray,
    fields: list[dict[str, Any]],
    dpi: int = 150,
) -> float:
    """Mean pixel change outside field boxes for an already-normalized pair."""
    diff = np.abs(in_img.astype(np.float32) - out_img.astype(np.float32)).mean(axis=2)
    mask = np.zeros_like(diff, dtype=bool)
    for row in fields:
        box = row.get("box_target")
        if not box:
            continue
        # Raster masking pads the box by 4 px at 300 dpi; use the equivalent
        # 4 px at verification dpi so expected spill is not counted.
        clip = _clip_box_px(box, mask.shape[1], mask.shape[0], dpi, pad=4)
        if clip is not None:
            x0, y0, x1, y1 = clip
            mask[y0:y1, x0:x1] = True

    outside = diff[~mask]
    if outside.size == 0:
        return 0.0
    return float(outside.mean()) / 255.0


def _normalized_text(text: str) -> str:
    """Collapse whitespace so extracted line breaks do not defeat matching."""
    return " ".join(str(text).split())


STRUCTURAL_STATUSES = {
    "anchor-missing",
    "degenerate-box",
    "not-located",
    "outside-page",
    "overlay-missing",
    "page-not-present",
    "page-type-mismatch",
}


def _base_status(row: dict[str, Any]) -> str:
    """Return the row status without a verification suffix from an earlier run."""
    status = str(row.get("status") or "")
    if status.endswith("-verify-failed"):
        return status[: -len("-verify-failed")]
    return status


def _field_box_text(page: pymupdf.Page, box: list[float] | None) -> str:
    """Return the text inside a field box in the output page's text frame."""
    if box_is_degenerate(box):
        return ""
    text_box = display_box_to_text_frame(page, box)
    return page.get_textbox(pymupdf.Rect(text_box)).strip()


def _text_contains(haystack: str, needle: str) -> bool:
    """Whitespace-tolerant substring check for extracted text."""
    if not needle:
        return False
    if needle in haystack:
        return True
    return _normalized_text(needle) in _normalized_text(haystack)


def verify_document(
    input_path: Path,
    output_path: Path,
    masked: MaskedDocument,
    page_count: int,
    page_numbers: list[int] | None = None,
    dpi: int = 150,
) -> VerifyReport:
    """Verify every page: old text removed, widgets gone, and field ink changed."""
    in_doc = pymupdf.open(str(input_path))
    out_doc = pymupdf.open(str(output_path))
    report = VerifyReport()
    try:
        if len(out_doc) != page_count:
            message = (
                f"output page count {len(out_doc)} differs from input {page_count}"
            )
            report.ok = False
            report.errors.append(message)
            report.warnings.append(message)

        leaks = document_leaks(out_doc)
        if leaks:
            report.ok = False
            report.errors.extend(leaks)
            report.warnings.extend(leaks)

        requested = sorted(set(page_numbers)) if page_numbers else list(range(1, page_count + 1))
        changed_values: list[float] = []
        total_checked = 0
        total_failed = 0
        for page_number in requested:
            if page_number < 1 or page_number > page_count:
                message = f"cannot verify page {page_number}: out of range 1..{page_count}"
                report.ok = False
                report.errors.append(message)
                report.warnings.append(message)
                report.pages[page_number] = {
                    "ok": False,
                    "old_removed": False,
                    "changed_outside_fields": 0.0,
                    "fields_checked": 0,
                    "fields_failed": 0,
                    "status": "out-of-range",
                }
                continue

            index = page_number - 1
            page_result = masked.page_results.get(index)
            fields = list(page_result.fields) if page_result is not None else []
            deskew = page_result.deskew if page_result is not None else None
            transform = page_result.transform if page_result is not None else None
            rotate_back = bool(deskew and deskew.get("mode") == "rotate-back")
            old_removed = True
            fields_checked = 0
            fields_failed = 0
            page_failures: list[str] = []

            if index >= len(out_doc):
                message = (
                    f"page {page_number} has no output page "
                    f"(output has {len(out_doc)} page(s))"
                )
                counted = sum(
                    1
                    for row in fields
                    if row.get("verify", True) is not False
                    or _base_status(row) in STRUCTURAL_STATUSES
                )
                report.ok = False
                report.errors.append(message)
                report.warnings.append(message)
                report.pages[page_number] = {
                    "ok": False,
                    "old_removed": False,
                    "changed_outside_fields": 0.0,
                    "fields_checked": counted,
                    "fields_failed": counted,
                    "status": "missing-output-page",
                }
                total_checked += counted
                total_failed += counted
                continue

            output_page = out_doc[index]
            input_page = in_doc[index] if index < len(in_doc) else None
            image_backed = bool(input_page is not None and page_is_image_backed(input_page))
            page_pair: tuple[np.ndarray, np.ndarray] | None = None
            if fields and input_page is not None:
                page_pair = _normalized_page_images(
                    input_page,
                    output_page,
                    deskew,
                    report.warnings,
                    dpi=dpi,
                    transform=transform,
                )
            pixel_unverified = (
                page_pair is None
                and any(row.get("verify", True) is not False for row in fields)
            )

            for row in fields:
                status = _base_status(row)
                structural = status in STRUCTURAL_STATUSES
                verify_enabled = row.get("verify", True) is not False
                if not structural and not verify_enabled:
                    continue
                fields_checked += 1
                failures: list[str] = []
                box = row.get("box_target")
                if status == "overlay-missing":
                    failures.append("configured overlay image is missing")
                elif status in ("not-located", "anchor-missing", "page-not-present"):
                    failures.append(
                        "configured field could not be located on the target page"
                    )
                elif status == "degenerate-box":
                    failures.append("field box is degenerate")
                elif status == "outside-page" or not box_has_page_area(box, output_page):
                    failures.append("field box is outside the output page")
                box_text = _field_box_text(output_page, box)

                if verify_enabled:
                    old = row.get("old_text", "")
                    if _text_contains(box_text, old):
                        failures.append("old text remains in the output field box")

                    if box and widgets_in_box(
                        output_page,
                        display_box_to_text_frame(output_page, box),
                    ):
                        failures.append("a form widget remains in the field box")
                    for entry in row.get("old_widget_values") or []:
                        value = ""
                        if isinstance(entry, dict):
                            value = str(entry.get("value") or "")
                        elif entry:
                            value = str(entry)
                        if _text_contains(box_text, value):
                            failures.append(
                                "old form widget value remains in the output field box"
                            )

                    box_has_image = False
                    if input_page is not None and box:
                        source_box = (
                            transform.unmap_box(box)
                            if transform is not None
                            and not transform.is_identity
                            else list(box)
                        )
                        box_has_image = box_intersects_image(
                            input_page,
                            display_box_to_text_frame(input_page, source_box),
                        )

                    if _needs_visible_ink_check(row, image_backed or box_has_image):
                        if page_pair is not None and box:
                            changed = _old_ink_changed_fraction(
                                page_pair[0],
                                page_pair[1],
                                box,
                                dpi,
                            )
                            if changed is None and row.get("kind") == "region":
                                # No paper/ink split, but the region may still
                                # hold visible structure.  Compare all box pixels.
                                changed = _region_box_changed_fraction(
                                    page_pair[0],
                                    page_pair[1],
                                    box,
                                    dpi,
                                )
                            same_text = (
                                row.get("kind") == "text"
                                and bool(row.get("new_text"))
                                and row.get("new_text") == row.get("old_text")
                            )
                            if changed is not None and changed < 0.25 and not same_text:
                                failures.append(
                                    "visible ink in the field box was not removed"
                                )
                            if (
                                page_pair is not None
                                and box
                                and not rotate_back
                                and row.get("kind") == "text"
                                and row.get("new_text")
                                and row.get("font_size_pt") is not None
                                and row.get("baseline_pt") is not None
                            ):
                                # A rotate-back page tilts the replacement text;
                                # a horizontal re-render would not line up with it.
                                residual = _residual_old_ink_fraction(
                                    page_pair[0],
                                    page_pair[1],
                                    box,
                                    dpi,
                                    str(row["new_text"]),
                                    float(row["font_size_pt"]),
                                    float(row["baseline_pt"]),
                                    row.get("draw_x_pt"),
                                )
                                if residual is not None and residual > 0.35:
                                    failures.append(
                                        "old ink remains outside the replacement text"
                                    )
                            expected = row.get("replacement_ink_fraction")
                            if (
                                page_pair is not None
                                and box
                                and row.get("kind") == "region"
                                and expected is not None
                            ):
                                actual = _box_ink_fraction(
                                    page_pair[1],
                                    box,
                                    dpi,
                                    paper_image=page_pair[0],
                                )
                                if (
                                    actual is not None
                                    and actual > float(expected) + 0.15
                                ):
                                    failures.append(
                                        "old ink remains in the signature region"
                                    )

                if failures:
                    old_removed = False
                    fields_failed += 1
                    _mark_row_verify_failed(row, failures)
                    page_failures.extend(
                        f"field {row.get('name', '?')}: {failure}"
                        for failure in failures
                    )

            changed_outside = 0.0
            if fields and page_pair is not None:
                changed_outside = _changed_outside_from_images(
                    page_pair[0],
                    page_pair[1],
                    fields,
                    dpi=dpi,
                )
                changed_values.append(changed_outside)

            if pixel_unverified:
                old_removed = False
                page_failures.append(
                    "pixel verification could not run for this page; "
                    "visible ink is unverified"
                )

            if page_failures:
                report.ok = False
                messages = [
                    f"page {page_number}: {failure}" for failure in page_failures
                ]
                report.warnings.extend(messages)
                report.errors.extend(messages)

            if not fields:
                status = "not-masked"
            elif not old_removed:
                status = "verification-failed"
                if any("old text remains" in failure for failure in page_failures):
                    status = "old-text-remains"
            else:
                status = "ok"

            total_checked += fields_checked
            total_failed += fields_failed
            report.pages[page_number] = {
                "ok": old_removed,
                "old_removed": old_removed,
                "changed_outside_fields": changed_outside,
                "fields_checked": fields_checked,
                "fields_failed": fields_failed,
                "status": status,
            }

        all_pages_removed = all(
            page.get("old_removed", True) for page in report.pages.values()
        )
        report.ok = report.ok and all_pages_removed
        report.summary = {
            "ok": report.ok,
            "old_removed": all_pages_removed and report.ok,
            "changed_outside_fields": max(changed_values) if changed_values else 0.0,
            "fields_checked": total_checked,
            "fields_failed": total_failed,
            "errors": list(report.errors),
        }
    finally:
        in_doc.close()
        out_doc.close()
    return report


__all__ = ["STRUCTURAL_STATUSES", "verify_document"]
