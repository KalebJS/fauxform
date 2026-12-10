"""Test 7: anchor_score is null for absolute boxes."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml
from PIL import Image, ImageDraw

from formmask_cli import main as cli_main
from formmask_core import load_config


def _absolute_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "anchor_score_test",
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
            },
        ],
    }
    path = tmp_path / "absolute.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_absolute_box_anchor_score_is_null(samples: Path, tmp_path: Path) -> None:
    cfg = _absolute_config(samples, tmp_path)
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
            "7",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    field = rec["fields"][0]
    assert field["name"] == "holder_name"
    assert field["anchor_score"] is None


def test_below_threshold_anchor_match_is_not_located(tmp_path: Path) -> None:
    pdf = tmp_path / "anchor_target.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((50, 80), "AAAA AAAA", fontsize=18)
    doc.save(str(pdf))
    doc.close()

    anchors = tmp_path / "anchors"
    anchors.mkdir()
    patch = Image.new("RGB", (208, 62), (255, 255, 255))
    draw = ImageDraw.Draw(patch)
    draw.text((10, 10), "ZZZZ ZZZZ", fill=(0, 0, 0))
    patch.save(anchors / "nomatch.png")

    config = tmp_path / "below_threshold.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "below-threshold",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {
                    "search_radius": 80,
                    "min_anchor_score": 0.99,
                },
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "secret",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "anchor": {
                            "patch": "anchors/nomatch.png",
                            "search": [40, 55, 100, 30],
                        },
                        "box": [45, 60, 200, 100],
                        "generator": {"type": "person_name"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 1
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    row = record["fields"][0]
    assert row["status"].startswith("anchor-missing")
    assert row["box_target"] is None
    assert any("below threshold" in warning for warning in record["warnings"])
    assert record["verify"]["ok"] is False


def test_min_anchor_score_must_be_between_zero_and_one(tmp_path: Path) -> None:
    pdf = tmp_path / "score.pdf"
    doc = pymupdf.open()
    doc.new_page(width=400, height=300)
    doc.save(str(pdf))
    doc.close()

    config = tmp_path / "bad_score.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "bad-score",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"min_anchor_score": 1.1},
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="min_anchor_score must be between 0 and 1"):
        load_config(config)
