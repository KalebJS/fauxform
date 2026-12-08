"""Test 7: anchor_score is null for absolute boxes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from formmask.cli import main as cli_main


def _absolute_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 1,
        "name": "anchor_score_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "holder_name",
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
