"""Test 10: generated values preserve the original text punctuation pattern."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf
import yaml

from formmask_cli import main as cli_main


def _format_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "format_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "account_number",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [222, 139, 294, 153],
                "generator": {"type": "digits", "groups": [4, 4, 4]},
                "verify": True,
            },
            {
                "name": "dob",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [222, 169, 272, 183],
                "generator": {"type": "date", "format": "auto"},
                "verify": True,
            },
        ],
    }
    path = tmp_path / "format.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_text_format_preserved(samples: Path, tmp_path: Path) -> None:
    cfg = _format_config(samples, tmp_path)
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
            "17",
        ]
    )
    assert ret == 0

    with open(out / "manifest.jsonl", "r", encoding="utf-8") as f:
        rec = json.loads(f.readline())

    out_doc = pymupdf.open(str(out / "form4471c.masked.pdf"))
    out_text = out_doc[0].get_text()

    acct_row = rec["fields"][0]
    assert re.fullmatch(r"\d{4} \d{4} \d{4}", acct_row["new_text"])
    assert acct_row["new_text"] in out_text
    assert "1234 5678 9012" not in out_text

    dob_row = rec["fields"][1]
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", dob_row["new_text"])
    assert dob_row["new_text"] in out_text
    assert "03/15/1985" not in out_text

    out_doc.close()
