"""Test 9: text-layer pages are never fully rasterized."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import yaml

from formmask_cli import main as cli_main


def _text_layer_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "text_layer_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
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
                "name": "title_region",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": [70, 55, 160, 80],
                "generator": {"type": "blank"},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "text_layer.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_text_layer_page_keeps_text_and_vectors(samples: Path, tmp_path: Path) -> None:
    cfg = _text_layer_config(samples, tmp_path)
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
            "13",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    out_doc = pymupdf.open(str(out / "form4471c.masked.pdf"))
    out_page = out_doc[0]

    # Page must remain a text-layer page: text present, not fully rasterized.
    assert len(out_page.get_text().strip()) > 0
    # A region patch may add a local raster image, but no full-page image.
    page_rect = out_page.rect
    for img in out_page.get_images():
        for rect in out_page.get_image_rects(img[0]):
            assert rect.width < page_rect.width or rect.height < page_rect.height
    # Some vector drawings may have been removed by the region redaction, but
    # the page must not have been flattened to zero drawings.
    assert len(out_page.get_drawings()) >= 1

    # Replaced value is present as text.
    holder_row = rec["fields"][0]
    assert holder_row["new_text"] in out_page.get_text()
    assert "Kaleb Smith" not in out_page.get_text()

    out_doc.close()
