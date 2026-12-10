"""Test 8: raster-path replacement text matches original ink height."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import yaml
from PIL import Image

from formmask_cli import main as cli_main
from formmask_core import pt_to_px
from formmask_masking.raster_layer import _raster_box_patch


def _font_size_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "font_size_test",
        "reference": {"pdf": str(samples / "form4471c_scan.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [210, 105, 290, 119],
                "generator": {"type": "person_name"},
                "verify": True,
            },
            {
                "name": "account_number",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [210, 135, 300, 149],
                "generator": {"type": "digits", "groups": [4, 4, 4]},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "font.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def _ink_height(img: np.ndarray, box: list[float], dpi: int) -> float:
    x0 = int(pt_to_px(box[0], dpi))
    y0 = int(pt_to_px(box[1], dpi))
    x1 = int(pt_to_px(box[2], dpi))
    y1 = int(pt_to_px(box[3], dpi))
    x0 = max(0, min(img.shape[1], x0))
    x1 = max(0, min(img.shape[1], x1))
    y0 = max(0, min(img.shape[0], y0))
    y1 = max(0, min(img.shape[0], y1))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    roi = gray[y0:y1, x0:x1]
    paper = int(np.median(roi))
    ink = (paper - roi) > 45
    row_coverage = ink.mean(axis=1)
    rule_rows = row_coverage > 0.55
    ink_clean = ink.copy()
    ink_clean[rule_rows, :] = False
    rows = np.any(ink_clean, axis=1)
    if not np.any(rows):
        return 0.0
    ys = np.where(rows)[0]
    return float(ys[-1] - ys[0] + 1)


def test_raster_replacement_font_size(samples: Path, tmp_path: Path) -> None:
    cfg = _font_size_config(samples, tmp_path)
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(samples / "form4471c_scan.pdf"),
            "--out",
            str(out),
            "--seed",
            "11",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    in_doc = pymupdf.open(str(samples / "form4471c_scan.pdf"))
    out_doc = pymupdf.open(str(out / "form4471c_scan.masked.pdf"))
    in_page = in_doc[0]
    out_page = out_doc[0]
    dpi = 300
    in_pix = in_page.get_pixmap(dpi=dpi)
    out_pix = out_page.get_pixmap(dpi=dpi)
    in_img = np.array(Image.frombytes("RGB", [in_pix.width, in_pix.height], in_pix.samples))
    out_img = np.array(Image.frombytes("RGB", [out_pix.width, out_pix.height], out_pix.samples))

    for fld in rec["fields"]:
        box = fld["box_target"]
        h_before = _ink_height(in_img, box, dpi)
        h_after = _ink_height(out_img, box, dpi)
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
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    paper = int(np.median(gray))
    ink = (paper - gray) > 45
    rows = np.any(ink, axis=1)
    assert np.any(rows)
    ys = np.where(rows)[0]
    height = float(ys[-1] - ys[0] + 1)

    expected = 12 * 300 / 72 * 0.72
    assert 0.8 * expected <= height <= 1.2 * expected
