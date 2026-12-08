"""Test 3: registration estimates known affine on a registered scan."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
import yaml

from formmask.anchors import load_anchor_patch, search_anchor
from formmask.cli import main as cli_main
from formmask.config import load_config
from formmask.registration import register_reference_to_target


def _reg_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 1,
        "name": "reg_test",
        "reference": {"pdf": str(samples / "form4471c_scan.pdf"), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 120, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "holder_name",
                "page": 1,
                "kind": "text",
                "anchor": {"patch": "anchors/title.png", "search": [70, 55, 120, 25]},
                "box": [222, 109, 276, 123],
                "generator": {"type": "person_name"},
            },
        ],
    }
    path = tmp_path / "reg.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_registration(samples: Path, tmp_path: Path) -> None:
    cfg_path = _reg_config(samples, tmp_path)
    cli_main(["anchors", "--config", str(cfg_path)])

    import pymupdf

    config = load_config(cfg_path)
    ref_doc = pymupdf.open(str(config.reference_pdf))
    tgt_doc = pymupdf.open(str(samples / "form4471c_registered.pdf"))
    reg = register_reference_to_target(
        ref_doc[config.reference_page - 1], tgt_doc[0], config.reference_dpi, config.name
    )

    assert abs(reg.angle_deg - 1.5) < 0.5
    assert abs(reg.scale - 0.99) < 0.01

    anchor = config.fields[0].anchor
    box, score, warn = search_anchor(
        tgt_doc[0],
        anchor,
        config.fields[0].box,
        config.reference_dpi,
        reg,
        cfg_path.parent,
        search_radius=int(config.get_default("search_radius", 60)),
        min_anchor_score=float(config.get_default("min_anchor_score", 0.72)),
    )
    assert score > 0.8

    ref_doc.close()
    tgt_doc.close()
