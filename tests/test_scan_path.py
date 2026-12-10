"""Test 2: raster/scan masking path."""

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
from formmask_masking import engine


def _scan_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "scan_path",
        "reference": {"pdf": str(samples / "form4471c_scan.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "page_1",
                "page": 1,
                "kind": "blank",
                "box": [210, 105, 290, 119],
                "generator": {"type": "blank"},
                "verify": True,
            },
            {
                "name": "account_number",
                "page_type": "page_1",
                "page": 1,
                "kind": "blank",
                "box": [210, 135, 300, 149],
                "generator": {"type": "blank"},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "scan.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_scan_path(samples: Path, tmp_path: Path) -> None:
    cfg = _scan_config(samples, tmp_path)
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
            "5",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    out_doc = pymupdf.open(str(out / "form4471c_scan.masked.pdf"))
    out_page = out_doc[0]
    assert out_page.get_text().strip() == ""

    in_doc = pymupdf.open(str(samples / "form4471c_scan.pdf"))
    in_page = in_doc[0]
    dpi = 300
    in_pix = in_page.get_pixmap(dpi=dpi)
    out_pix = out_page.get_pixmap(dpi=dpi)
    in_img = np.array(Image.frombytes("RGB", [in_pix.width, in_pix.height], in_pix.samples))
    out_img = np.array(Image.frombytes("RGB", [out_pix.width, out_pix.height], out_pix.samples))
    in_gray = cv2.cvtColor(in_img, cv2.COLOR_RGB2GRAY)
    out_gray = cv2.cvtColor(out_img, cv2.COLOR_RGB2GRAY)

    # Field box for holder_name.
    box = [210, 105, 290, 119]
    x0 = int(pt_to_px(box[0], dpi))
    y0 = int(pt_to_px(box[1], dpi))
    x1 = int(pt_to_px(box[2], dpi))
    y1 = int(pt_to_px(box[3], dpi))

    paper = int(np.median(in_gray[y0:y1, x0:x1]))
    in_mask = (paper - in_gray[y0:y1, x0:x1]) > 45
    out_mask = (paper - out_gray[y0:y1, x0:x1]) > 45
    # Thin high-coverage columns are form rules and must be preserved; compare
    # only the non-rule columns for old ink removal.
    rule_columns = in_mask.mean(axis=0) > 0.75
    rule_zone = np.convolve(
        rule_columns.astype(np.uint8), np.ones(9, dtype=np.uint8), mode="same"
    ) > 0
    content_columns = ~rule_zone
    assert out_mask[:, content_columns].mean() <= (
        0.02 * in_mask[:, content_columns].mean()
    )
    if rule_columns.any():
        assert out_mask[:, rule_columns].mean() > 0.5 * in_mask[:, rule_columns].mean()

    # Rule row continuity: horizontal line at y≈121 should still be mostly ink.
    y_rule = int(121 * dpi / 72)
    rule_x0 = int(pt_to_px(222, dpi))
    rule_x1 = int(pt_to_px(340, dpi))
    in_rule = in_gray[y_rule : y_rule + 2, rule_x0:rule_x1]
    out_rule = out_gray[y_rule : y_rule + 2, rule_x0:rule_x1]
    in_rule_ink = np.mean((paper - in_rule) > 45)
    out_rule_ink = np.mean((paper - out_rule) > 45)
    assert out_rule_ink >= 0.9 * in_rule_ink

    # No pixel changes outside field boxes.
    diff = np.abs(in_img.astype(np.float32) - out_img.astype(np.float32)).mean(axis=2)
    mask = np.zeros_like(diff, dtype=bool)
    for fld in rec["fields"]:
        b = fld["box_target"]
        mx0 = int(max(0, pt_to_px(b[0], dpi) - 4))
        my0 = int(max(0, pt_to_px(b[1], dpi) - 4))
        mx1 = int(min(mask.shape[1], pt_to_px(b[2], dpi) + 4))
        my1 = int(min(mask.shape[0], pt_to_px(b[3], dpi) + 4))
        mask[my0:my1, mx0:mx1] = True
    outside = diff[~mask]
    changed_frac = np.mean(outside > 2)  # pixels shifted by >2 intensity
    assert changed_frac <= 0.001

    in_doc.close()
    out_doc.close()


def test_image_only_page_without_work_is_not_rendered(
    tmp_path: Path, monkeypatch
) -> None:
    """A page with no fields and no normalization skips the 300 dpi render."""
    source = tmp_path / "blank.png"
    pixels = np.full((200, 300, 3), 255, dtype=np.uint8)
    Image.fromarray(pixels).save(source)

    doc = pymupdf.open()
    try:
        page = doc.new_page(width=300, height=200)
        page.insert_image(page.rect, filename=str(source))

        def fail_render(*args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("image-only page was rendered for no work")

        monkeypatch.setattr(engine, "page_to_numpy", fail_render)
        result = engine.mask_page(doc, 0, [], None, None)

        assert result.image is None
        assert result.raster is False
    finally:
        doc.close()
