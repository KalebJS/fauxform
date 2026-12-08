"""Test 7: dry-run prints a plan and writes nothing."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from formmask.cli import main as cli_main


def _dry_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 1,
        "name": "dry_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [],
    }
    path = tmp_path / "dry.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_cli_dry_run(samples: Path, tmp_path: Path, capsys) -> None:
    cfg = _dry_config(samples, tmp_path)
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
            "1",
            "--dry-run",
        ]
    )
    captured = capsys.readouterr()
    assert ret == 0
    assert "dry-run" in captured.out
    assert not any(out.iterdir())
