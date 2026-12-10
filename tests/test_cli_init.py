"""`formmask init` writes the unified page-type config."""

from __future__ import annotations

from pathlib import Path

import yaml

from formmask_cli import main as cli_main
from formmask_core import load_config


def test_init_writes_a_single_page_type(tmp_path: Path) -> None:
    out = tmp_path / "form.yaml"

    assert cli_main(["init", "--pdf", "form.pdf", "--out", str(out)]) == 0

    raw = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    assert raw["reference"] == {
        "pdf": "form.pdf",
        "dpi": 150,
        "pages": {"page_1": 1},
    }
    assert raw["fields"] == []
    assert load_config(out).reference_pages == {"page_1": 1}


def test_init_accepts_page_types(tmp_path: Path) -> None:
    out = tmp_path / "statement.yaml"

    assert (
        cli_main(
            [
                "init",
                "--pdf",
                "statement.pdf",
                "--out",
                str(out),
                "--page-type",
                "summary=1",
                "--page-type",
                "transactions=2",
            ]
        )
        == 0
    )

    raw = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert raw["reference"]["pages"] == {"summary": 1, "transactions": 2}
    assert "page" not in raw["reference"]


def test_init_rejects_a_bad_page_type(tmp_path: Path) -> None:
    out = tmp_path / "form.yaml"

    assert (
        cli_main(
            [
                "init",
                "--pdf",
                "form.pdf",
                "--out",
                str(out),
                "--page-type",
                "summary",
            ]
        )
        == 2
    )
    assert not out.exists()
