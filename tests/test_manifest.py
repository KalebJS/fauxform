"""Test 4: manifest record shape and verify flags."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from fauxform_cli import main as cli_main


def _manifest_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "manifest_test",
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
    path = tmp_path / "manifest.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_manifest(samples: Path, tmp_path: Path) -> None:
    cfg = _manifest_config(samples, tmp_path)
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(samples),
            "--out",
            str(out),
            "--seed",
            "9",
        ]
    )
    assert ret == 0

    # Collect PDF inputs resolved by the run command.
    inputs = list(samples.glob("*.pdf"))
    records = []
    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))

    assert len(records) == len(inputs)
    for rec in records:
        assert rec["input"]
        assert rec["output"]
        assert rec["sha256_in"]
        assert rec["sha256_out"]
        assert "registration" in rec
        assert "fields" in rec and len(rec["fields"]) >= 1
        assert rec["verify"]["old_removed"] is True
        assert "warnings" in rec
