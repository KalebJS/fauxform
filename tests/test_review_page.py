"""Test 6: review.html generation."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from fauxform_cli import main as cli_main
from fauxform_pipeline.review import generate_review


def _review_config(samples: Path, tmp_path: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "review_test",
        "reference": {"pdf": str(samples / "form4471c.pdf"), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {"name": "holder_name", "page_type": "page_1", "page": 1, "kind": "text", "box": [222, 109, 276, 123], "generator": {"type": "person_name"}},
            {"name": "account_number", "page_type": "page_1", "page": 1, "kind": "text", "box": [222, 139, 294, 153], "generator": {"type": "digits", "groups": [4, 4, 4]}},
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


def test_review_resolves_a_relative_input_path_against_the_out_dir(
    tmp_path: Path,
) -> None:
    import base64

    import pymupdf

    source = tmp_path / "incoming" / "form.pdf"
    source.parent.mkdir()
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "ALICE ORIGINAL", fontsize=14)
    doc.save(str(source))
    doc.close()

    out = tmp_path / "out"
    out.mkdir()
    masked = out / "form.masked.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "REPLACED VALUE", fontsize=14)
    doc.save(str(masked))
    doc.close()

    record = {
        "input": "form.pdf",
        "input_path": "../incoming/form.pdf",
        "output": "form.masked.pdf",
        "page_count": 1,
        "fields": [
            {
                "name": "holder_name",
                "page": 1,
                "kind": "text",
                "box_ref": [85, 80, 250, 115],
                "box_target": [85, 80, 250, 115],
                "box_source": [85, 80, 250, 115],
                "old_text": "ALICE ORIGINAL",
                "new_text": "REPLACED VALUE",
                "status": "replaced",
                "generator": "person_name",
            }
        ],
        "verify": {"ok": True},
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert cli_main(["review", "--out", str(out)]) == 0
    html = (out / "review.html").read_text(encoding="utf-8")
    images = re.findall(r'<img class="crop" src="data:image/png;base64,([^"]+)"', html)
    assert len(images) == 2
    assert base64.b64decode(images[0]) != base64.b64decode(images[1])


def test_review_uses_manifest_input_path_outside_out_dir(tmp_path: Path) -> None:
    """API-style output keeps the source PDF elsewhere; before/after must differ."""
    import base64

    import pymupdf

    source = tmp_path / "incoming" / "form.pdf"
    source.parent.mkdir()
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "ALICE ORIGINAL", fontsize=14)
    doc.save(str(source))
    doc.close()

    out = tmp_path / "out"
    run_dir = out / "abc123"
    run_dir.mkdir(parents=True)
    masked = run_dir / "form.masked.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "REPLACED VALUE", fontsize=14)
    doc.save(str(masked))
    doc.close()

    record = {
        "input": "form.pdf",
        "input_path": str(source.resolve()),
        "output": "abc123/form.masked.pdf",
        "page_count": 1,
        "fields": [
            {
                "name": "holder_name",
                "page": 1,
                "kind": "text",
                "box_ref": [85, 80, 250, 115],
                "box_target": [85, 80, 250, 115],
                "box_source": [85, 80, 250, 115],
                "old_text": "ALICE ORIGINAL",
                "new_text": "REPLACED VALUE",
                "status": "replaced",
                "generator": "person_name",
            }
        ],
        "verify": {"ok": True},
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    generate_review(out)
    html = (out / "review.html").read_text(encoding="utf-8")
    images = re.findall(r'<img class="crop" src="data:image/png;base64,([^"]+)"', html)
    assert len(images) == 2
    assert base64.b64decode(images[0]) != base64.b64decode(images[1])


def test_review_fails_when_the_manifest_is_missing(tmp_path: Path, capsys) -> None:
    out = tmp_path / "missing"

    assert cli_main(["review", "--out", str(out)]) == 1
    assert "manifest not found" in capsys.readouterr().err
    assert not (out / "review.html").exists()


def test_review_handles_malformed_field_containers(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    record = {
        "input": "form.pdf",
        "output": "form.masked.pdf",
        "page_count": 1,
        "fields": {"not": "a list"},
        "verify": {"ok": False},
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert cli_main(["review", "--out", str(out)]) == 0
    html = (out / "review.html").read_text(encoding="utf-8")

    assert "Skipped 1 field(s)" in html
    assert "manifest fields must be a list, got dict" in html
    assert '<img class="crop"' not in html


def test_review_skips_fields_outside_the_page_range(tmp_path: Path) -> None:
    import pymupdf

    source = tmp_path / "form.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "ALICE", fontsize=14)
    doc.save(str(source))
    doc.close()

    out = tmp_path / "out"
    out.mkdir()
    masked = out / "form.masked.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((100, 100), "BOB", fontsize=14)
    doc.save(str(masked))
    doc.close()

    record = {
        "input": "form.pdf",
        "input_path": str(source.resolve()),
        "output": "form.masked.pdf",
        "page_count": 1,
        "fields": [
            {
                "name": "off_page",
                "page": 2,
                "kind": "text",
                "box_ref": [85, 80, 250, 115],
                "box_target": [85, 80, 250, 115],
                "box_source": [85, 80, 250, 115],
                "status": "replaced",
            },
            {
                "name": "bad_page",
                "page": "nope",
                "kind": "text",
                "box_ref": [85, 80, 250, 115],
                "box_target": [85, 80, 250, 115],
                "box_source": [85, 80, 250, 115],
                "status": "replaced",
            },
        ],
        "verify": {"ok": True},
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert cli_main(["review", "--out", str(out)]) == 0
    html = (out / "review.html").read_text(encoding="utf-8")
    assert "Skipped 2 field(s)" in html
    assert "page 2 is outside the PDF page range" in html
    assert "invalid field page" in html
    assert '<img class="crop"' not in html
