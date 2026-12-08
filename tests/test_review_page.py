"""Test 6: review.html generation."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from formmask.cli import main as cli_main


def _review_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 1,
        "name": "review_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {"name": "holder_name", "page": 1, "kind": "text", "box": [222, 109, 276, 123], "generator": {"type": "person_name"}},
            {"name": "account_number", "page": 1, "kind": "text", "box": [222, 139, 294, 153], "generator": {"type": "digits", "groups": [4, 4, 4]}},
        ],
    }
    path = tmp_path / "review.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_review_page(samples: Path, tmp_path: Path) -> None:
    cfg = _review_config(samples, tmp_path)
    out = tmp_path / "out"
    cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(samples / "form4471c.pdf"),
            "--out",
            str(out),
            "--seed",
            "2",
            "--review",
        ]
    )
    review = out / "review.html"
    assert review.exists()
    html = review.read_text(encoding="utf-8")
    imgs = re.findall(r"<img", html)
    assert len(imgs) == 4  # 2 fields * before/after
    for name in ("holder_name", "account_number"):
        assert f'data-field="{name}"' in html

    # Thumbnails are constrained and do not upscale.
    assert '.crop { max-height: 110px; max-width: 100%; width: auto;' in html
    assert 'class="crop"' in html

    # Table uses fixed layout and has a sticky header.
    assert 'table-layout: fixed;' in html
    assert 'thead th { position: sticky; top: 0;' in html

    # Column widths: field header fixed, crop columns 33% each.
    assert '.col-field { width: 140px; }' in html
    assert '.col-before { width: 33%; }' in html
    assert '.col-after { width: 33%; }' in html
    assert 'th:nth-child(3) { width: 140px; }' in html

    # Generator type shown next to the field name.
    assert 'holder_name · person_name' in html
    assert 'account_number · digits' in html

    # Manifest is collapsed into details/summary.
    assert '<details>' in html and '<summary>manifest</summary>' in html

    # Null anchor_score renders as an em dash, not None / 1.0.
    assert '"anchor_score": "—"' in html

    # Hide-ticked toggle and review counter.
    assert 'id="hideTicked"' in html
    assert 'id="counter"' in html
