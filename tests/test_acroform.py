"""AcroForm widget values inside field boxes are removed, not left in /Annots."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import yaml

from fauxform_cli import main as cli_main

OLD_VALUE = "ACCOUNT 1234"


def _make_widget_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((70, 100), "Account:", fontsize=12)
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "account"
    widget.field_value = OLD_VALUE
    widget.rect = pymupdf.Rect(140, 85, 320, 110)
    widget.text_fontsize = 12
    page.add_widget(widget)
    doc.save(str(path))
    doc.close()


def _config(tmp_path: Path, pdf: Path) -> Path:
    path = tmp_path / "acroform.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "acroform",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "account",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [135, 82, 325, 113],
                        "generator": {"type": "digits", "groups": [4, 4, 4], "separator": " "},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_widget_value_is_removed_from_annots(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_widget_pdf(pdf)
    config = _config(tmp_path, pdf)
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "3"]
        )
        == 0
    )

    doc = pymupdf.open(str(out / "form.masked.pdf"))
    try:
        page = doc[0]
        assert list(page.widgets()) == []
        assert OLD_VALUE not in page.get_text()
        assert "Account:" in page.get_text()
    finally:
        doc.close()

    record = json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    row = record["fields"][0]
    assert row["old_text"] == OLD_VALUE
    assert row["old_widget_values"] == [{"name": "account", "value": OLD_VALUE}]
    assert record["verify"]["ok"] is True
