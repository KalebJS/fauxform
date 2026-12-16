"""Test 7: dry-run prints a plan and writes nothing."""

from __future__ import annotations

from pathlib import Path

import yaml

from fauxform_cli import main as cli_main


def _dry_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "dry_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "dpi": 150, "pages": {"page_1": 1}},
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


def test_cli_init_creates_missing_parent_directories(
    samples: Path, tmp_path: Path
) -> None:
    out = tmp_path / "missing" / "dir" / "config.yaml"

    assert (
        cli_main(
            [
                "init",
                "--pdf",
                str(samples / "form4471c.pdf"),
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert out.exists()


def test_cli_rejects_invalid_page_and_limit_bounds(
    samples: Path, tmp_path: Path, capsys
) -> None:
    cfg = _dry_config(samples, tmp_path)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "init",
                "--pdf",
                str(samples / "form4471c.pdf"),
                "--out",
                str(tmp_path / "invalid.yaml"),
                "--page",
                "0",
            ]
        )
        == 2
    )
    assert not (tmp_path / "invalid.yaml").exists()
    assert "page must be >= 1" in capsys.readouterr().err

    for limit in ("-1", "0"):
        assert (
            cli_main(
                [
                    "run",
                    "--config",
                    str(cfg),
                    "--input",
                    str(samples / "form4471c.pdf"),
                    "--out",
                    str(out),
                    "--limit",
                    limit,
                ]
            )
            == 2
        )
        assert "limit must be >= 1" in capsys.readouterr().err
    assert not (out / "manifest.jsonl").exists()

    assert (
        cli_main(
            [
                "doctor",
                "--config",
                str(cfg),
                "--input",
                str(samples / "form4471c.pdf"),
                "--page",
                "0",
            ]
        )
        == 2
    )
    assert "page must be >= 1" in capsys.readouterr().err
