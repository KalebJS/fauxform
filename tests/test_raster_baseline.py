"""Test 12: raster replacement baseline matches the original ink baseline."""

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


def _scan_text_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "baseline_test",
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
            {
                "name": "dob",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [210, 165, 300, 179],
                "generator": {"type": "date", "format": "%m/%d/%Y", "min_age": 21, "max_age": 80},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "baseline.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def _ink_bottom_px(img: np.ndarray, box: list[float], dpi: int) -> int | None:
    x0 = int(pt_to_px(box[0], dpi))
    y0 = int(pt_to_px(box[1], dpi))
    x1 = int(pt_to_px(box[2], dpi))
    y1 = int(pt_to_px(box[3], dpi))
    x0 = max(0, min(img.shape[1], x0))
    x1 = max(0, min(img.shape[1], x1))
    y0 = max(0, min(img.shape[0], y0))
    y1 = max(0, min(img.shape[0], y1))
    if x1 <= x0 or y1 <= y0:
        return None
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
        return None
    return int(y0 + int(np.where(rows)[0][-1]))


def test_raster_baseline_matches_original(scan_pdf: Path, tmp_path: Path) -> None:
    cfg = _scan_text_config(Path(scan_pdf).parent, tmp_path)
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(scan_pdf),
            "--out",
            str(out),
            "--seed",
            "3",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    in_doc = pymupdf.open(str(scan_pdf))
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
        before = _ink_bottom_px(in_img, box, dpi)
        after = _ink_bottom_px(out_img, box, dpi)
        assert before is not None and after is not None, f"{fld['name']}: could not measure baseline"
        assert abs(after - before) <= 2, (
            f"{fld['name']} baseline drift: before={before}px after={after}px"
        )

    in_doc.close()
    out_doc.close()
