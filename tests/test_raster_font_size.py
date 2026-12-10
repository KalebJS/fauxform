"""Test 8: raster-path replacement text matches original ink height."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pymupdf
import pytest
import yaml
from PIL import Image, ImageDraw

from formmask_cli import main as cli_main
from formmask_core import load_config, pt_to_px
from formmask_masking.geometry import thin_rule_lines
from formmask_masking.raster_layer import (
    _ink_bottom_px,
    _measure_ink_height,
    _pil_font,
    _raster_box_patch,
)
from formmask_pipeline.observe import normalized_target_image, observe_page


def _font_size_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "font_size_test",
        "reference": {"pdf": str(samples / "form4471c_scan.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off"},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                # Real field box: it includes the vertical border tick at
                # x=222, which must not be measured as glyph ink.
                "box": [222, 109, 276, 123],
                "generator": {"type": "person_name"},
                "verify": True,
            },
            {
                "name": "account_number",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [222, 139, 294, 153],
                "generator": {"type": "digits", "groups": [4, 4, 4]},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "font.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def _expand_runs(mask: np.ndarray, radius: int) -> np.ndarray:
    """Widen a 1-D rule mask to include antialiased edges."""
    expanded = mask.copy()
    for shift in range(1, radius + 1):
        expanded[shift:] |= mask[:-shift]
        expanded[:-shift] |= mask[shift:]
    return expanded


def _glyph_height(img: np.ndarray, box: list[float], dpi: int) -> float:
    """Measure glyph-only ink height, ignoring rules and sparse rule edges."""
    x0 = max(0, min(img.shape[1], int(pt_to_px(box[0], dpi))))
    y0 = max(0, min(img.shape[0], int(pt_to_px(box[1], dpi))))
    x1 = max(0, min(img.shape[1], int(pt_to_px(box[2], dpi))))
    y1 = max(0, min(img.shape[0], int(pt_to_px(box[3], dpi))))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    gray = np.dot(img[..., :3], [0.299, 0.587, 0.114]).astype(np.uint8)
    roi = gray[y0:y1, x0:x1]
    paper = int(np.median(roi))
    ink = np.abs(roi.astype(np.int16) - paper) > 45
    max_rule = max(2, int(round(3.0 * dpi / 72.0)))
    rule_rows = _expand_runs(thin_rule_lines(ink.mean(axis=1), 0.55, max_rule), 2)
    rule_cols = _expand_runs(thin_rule_lines(ink.mean(axis=0), 0.55, max_rule), 1)
    clean = ink.copy()
    clean[rule_rows, :] = False
    clean[:, rule_cols] = False
    if not np.any(clean):
        clean = ink

    coverage = clean.mean(axis=1)
    peak = float(coverage.max())
    floor = 0.1 * peak
    rows = np.where(np.any(clean, axis=1))[0]
    if not rows.size:
        return 0.0
    top, bottom = int(rows[0]), int(rows[-1])
    while top <= bottom and coverage[top] < floor:
        top += 1
    while bottom >= top and coverage[bottom] < floor:
        bottom -= 1
    if top > bottom:
        return 0.0
    return float(bottom - top + 1)


@pytest.mark.parametrize(
    "pdf_name",
    ["form4471c_scan.pdf", "form4471c_registered.pdf"],
)
def test_raster_replacement_font_size(samples: Path, tmp_path: Path, pdf_name: str) -> None:
    cfg = _font_size_config(samples, tmp_path)
    input_pdf = samples / pdf_name
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(input_pdf),
            "--out",
            str(out),
            "--seed",
            "11",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    config = load_config(cfg)
    in_doc = pymupdf.open(str(input_pdf))
    out_doc = pymupdf.open(str(out / f"{input_pdf.stem}.masked.pdf"))
    dpi = 300
    observation = observe_page(config, in_doc[0], 1)
    in_img = normalized_target_image(in_doc[0], observation.preprocess, dpi)
    out_pix = out_doc[0].get_pixmap(dpi=dpi)
    out_img = np.frombuffer(out_pix.samples, dtype=np.uint8).reshape(
        out_pix.height, out_pix.width, out_pix.n
    )

    for fld in rec["fields"]:
        box = fld["box_target"]
        h_before = _glyph_height(in_img, box, dpi)
        h_after = _glyph_height(out_img, box, dpi)
        if h_before > 0:
            assert 0.85 <= h_after / h_before <= 1.15, (
                f"{fld['name']} glyph height mismatch: before={h_before:.1f}px after={h_after:.1f}px"
            )

    in_doc.close()
    out_doc.close()


def test_text_page_patch_uses_point_font_size() -> None:
    """A local text-page patch must scale ``font_size_pt`` by the render dpi."""
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=400, height=300)
        page.insert_text((50, 100), "OLD", fontsize=12)
        box = [45, 80, 150, 110]
        patch = _raster_box_patch(page, box, "NEW", dpi=300, font_size_pt=12)
    finally:
        doc.close()

    img = np.array(patch)
    gray = np.dot(img[..., :3], [0.299, 0.587, 0.114]).astype(np.uint8)
    paper = int(np.median(gray))
    ink = np.abs(gray.astype(np.int16) - paper) > 45
    rows = np.any(ink, axis=1)
    assert np.any(rows)
    ys = np.where(rows)[0]
    height = float(ys[-1] - ys[0] + 1)

    expected = 12 * 300 / 72 * 0.72
    assert 0.8 * expected <= height <= 1.2 * expected


def test_measure_ink_height_ignores_vertical_tick() -> None:
    dpi = 300
    image = Image.new("L", (240, 120), 255)
    draw = ImageDraw.Draw(image)
    font = _pil_font(10 * dpi / 72)
    draw.text((24, 90), "Kaleb", font=font, fill=0, anchor="ls")
    text_only = np.array(image)

    ink = np.abs(text_only.astype(np.int16) - 255) > 45
    rows = np.where(np.any(ink, axis=1))[0]
    expected = float(rows[-1] - rows[0] + 1)

    with_tick = text_only.copy()
    with_tick[20:90, 8:12] = 0
    measured = _measure_ink_height(with_tick, [0, 0, 240, 120], paper=255, dpi=dpi)
    assert abs(measured - expected) <= 2.0, (measured, expected)

    # A single narrow glyph must not collapse to zero when rule cleanup
    # removes its stem.
    stem_only = np.full((120, 240), 255, dtype=np.uint8)
    stem_only[20:90, 8:12] = 0
    fallback = _measure_ink_height(stem_only, [0, 0, 240, 120], paper=255, dpi=dpi)
    assert 65 <= fallback <= 75


def test_ink_bottom_ignores_vertical_tick_below_text() -> None:
    dpi = 300
    image = Image.new("L", (240, 120), 255)
    draw = ImageDraw.Draw(image)
    draw.text((24, 90), "Kaleb", font=_pil_font(10 * dpi / 72), fill=0, anchor="ls")
    gray = np.array(image)
    gray[20:115, 8:12] = 0

    bottom = _ink_bottom_px(gray, [0, 0, 240, 120], paper=255, dpi=dpi)
    assert bottom is not None
    assert abs(bottom - 89) <= 2
