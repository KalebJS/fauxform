"""Test 1: text-layer masking roundtrip."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import yaml
from PIL import Image

from fauxform_cli import main as cli_main


def _text_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "text_roundtrip",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [222, 109, 276, 123],
                "generator": {"type": "person_name", "key": "holder"},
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
    path = tmp_path / "text.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_text_path_roundtrip(samples: Path, tmp_path: Path) -> None:
    cfg = _text_config(samples, tmp_path)
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(samples / "form4471c.pdf"),
            "--out",
            str(out),
            "--seed",
            "3",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    in_doc = pymupdf.open(str(samples / "form4471c.pdf"))
    out_doc = pymupdf.open(str(out / "form4471c.masked.pdf"))
    in_page = in_doc[0]
    out_page = out_doc[0]

    # Old holder name gone, new present.
    out_text = out_page.get_text()
    assert "Kaleb Smith" not in out_text
    assert rec["fields"][0]["new_text"] in out_text

    # Neighbouring field (title) unchanged.
    assert "Form 4471-C" in out_text

    # Rule row under the holder field still drawn.
    # The horizontal rule is at y≈121 (from top). Render both pages and compare ink
    # fraction on that rule row inside x=[222, 340].
    dpi = 200
    in_pix = in_page.get_pixmap(dpi=dpi)
    out_pix = out_page.get_pixmap(dpi=dpi)
    in_img = np.array(
        Image.frombytes("RGB", [in_pix.width, in_pix.height], in_pix.samples)
    )
    out_img = np.array(
        Image.frombytes("RGB", [out_pix.width, out_pix.height], out_pix.samples)
    )

    x0 = int(222 * dpi / 72)
    x1 = int(340 * dpi / 72)
    y = int(121 * dpi / 72)
    in_row = in_img[y : y + 2, x0:x1]
    out_row = out_img[y : y + 2, x0:x1]
    in_ink = np.mean((255 - cv2.cvtColor(in_row, cv2.COLOR_RGB2GRAY)) > 45)
    out_ink = np.mean((255 - cv2.cvtColor(out_row, cv2.COLOR_RGB2GRAY)) > 45)
    assert out_ink >= 0.95 * in_ink

    in_doc.close()
    out_doc.close()
