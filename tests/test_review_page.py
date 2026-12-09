"""Test 6: review.html generation."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from formmask_cli import main as cli_main
from formmask_pipeline.review import generate_review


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


def test_review_escapes_manifest_and_config_values(samples: Path, tmp_path: Path) -> None:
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
        ]
    )

    manifest = out / "manifest.jsonl"
    records = [
        json.loads(line)
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    records[0]["input"] = '<img src=x onerror=alert(1)>.pdf'
    records[0]["fields"][0]["name"] = '<script>alert("field")</script>'
    records[0]["fields"][0]["generator"] = '<svg onload=alert(2)>'
    manifest.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )

    generate_review(out)
    html = (out / "review.html").read_text(encoding="utf-8")

    assert '<img src=x onerror=alert(1)>.pdf' not in html
    assert '&lt;img src=x onerror=alert(1)&gt;.pdf' in html
    assert '<script>alert("field")</script>' not in html
    assert '&lt;script&gt;alert("field")&lt;/script&gt;' in html
    assert '<svg onload=alert(2)>' not in html
    assert '&lt;svg onload=alert(2)&gt;' in html
