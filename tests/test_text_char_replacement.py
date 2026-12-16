"""Character-level text replacement: labels stay, multi-span values keep style."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from fauxform_cli import main as cli_main

ROOT = Path(__file__).parent.parent
EXAMPLES = ROOT / "examples" / "real_forms"


def _write_config(path: Path, pdf: Path, fields: list[dict]) -> Path:
    config = {
        "version": 2,
        "name": path.stem,
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
        "recognition": {"ocr": "never"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": fields,
    }
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def _manifest(out: Path) -> dict:
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


def _row(record: dict, name: str) -> dict:
    return next(field for field in record["fields"] if field["name"] == name)


def _inserted_spans(page: pymupdf.Page, text: str) -> list[dict]:
    spans = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if text in span.get("text", ""):
                    spans.append(span)
    return spans


def test_box_that_grazes_label_keeps_text_path(tmp_path: Path) -> None:
    pdf = tmp_path / "label_grazing.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), "Today's Date (mm/dd/yyyy)", fontsize=7, fontname="helv")
    page.insert_text((72, 110), "12/10/2026", fontsize=10, fontname="helv")
    value_box = list(page.search_for("12/10/2026")[0])
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "label_grazing.yaml",
        pdf,
        [
            {
                "name": "sign_date",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": value_box,
                "generator": {"type": "date", "format": "auto"},
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "5"]
        )
        == 0
    )

    record = _manifest(out)
    row = _row(record, "sign_date")
    assert row["status"] == "replaced"
    assert row["raster_fallback"] is False
    assert row["old_text"] == "12/10/2026"
    assert not any("fell back to raster" in warning for warning in record["warnings"])

    masked = pymupdf.open(str(out / "label_grazing.masked.pdf"))
    try:
        page = masked[0]
        text = page.get_text()
        assert "Today's Date (mm/dd/yyyy)" in text
        assert "12/10/2026" not in text
        assert row["new_text"] in text
        spans = _inserted_spans(page, row["new_text"])
        assert spans
        assert spans[0]["size"] == pytest.approx(10)
    finally:
        masked.close()
    assert record["verify"]["ok"] is True


def test_value_split_across_font_spans_keeps_surrounding_text(tmp_path: Path) -> None:
    pdf = tmp_path / "mixed_spans.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((40, 100), "Expires 0", fontsize=8, fontname="tiro")
    offset = pymupdf.get_text_length("Expires 0", fontname="tiro", fontsize=8)
    page.insert_text((40 + offset, 100), "5/31/2027", fontsize=8, fontname="tibo")

    stream: list[dict] = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for char in span.get("chars", []):
                    stream.append(char)
    joined = "".join(char["c"] for char in stream)
    start = joined.index("05/31/2027")
    value_chars = stream[start : start + len("05/31/2027")]
    value_box = [
        min(char["bbox"][0] for char in value_chars),
        min(char["bbox"][1] for char in value_chars),
        max(char["bbox"][2] for char in value_chars),
        max(char["bbox"][3] for char in value_chars),
    ]
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "mixed_spans.yaml",
        pdf,
        [
            {
                "name": "printed_date",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": value_box,
                "generator": {"type": "date", "format": "auto"},
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "6"]
        )
        == 0
    )

    record = _manifest(out)
    row = _row(record, "printed_date")
    assert row["status"] == "replaced"
    assert row["raster_fallback"] is False
    assert row["old_text"] == "05/31/2027"

    masked = pymupdf.open(str(out / "mixed_spans.masked.pdf"))
    try:
        page = masked[0]
        text = page.get_text()
        assert "Expires" in text
        assert "05/31/2027" not in text
        assert row["new_text"] in text
        spans = _inserted_spans(page, row["new_text"])
        assert spans
        assert spans[0]["size"] == pytest.approx(8)
    finally:
        masked.close()
    assert record["verify"]["ok"] is True


def test_comb_value_uses_text_path_and_keeps_label(tmp_path: Path) -> None:
    pdf = tmp_path / "comb_value.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 90), "U.S. Social Security Number", fontsize=7, fontname="helv")
    for index, digit in enumerate("987654321"):
        page.insert_text((72 + index * 9, 110), digit, fontsize=10, fontname="helv")
    spans = [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line.get("spans", [])
        if span["text"].strip().isdigit()
    ]
    value_box = [
        min(span["bbox"][0] for span in spans),
        min(span["bbox"][1] for span in spans),
        max(span["bbox"][2] for span in spans),
        max(span["bbox"][3] for span in spans),
    ]
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "comb_value.yaml",
        pdf,
        [
            {
                "name": "ssn",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": value_box,
                "generator": {"type": "digits", "groups": [3, 2, 4], "separator": "-"},
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "7"]
        )
        == 0
    )

    record = _manifest(out)
    row = _row(record, "ssn")
    assert row["status"] == "replaced"
    assert row["raster_fallback"] is False
    assert "".join(char for char in row["old_text"] if char.isdigit()) == "987654321"

    masked = pymupdf.open(str(out / "comb_value.masked.pdf"))
    try:
        page = masked[0]
        text = page.get_text()
        assert "U.S. Social Security Number" in text
        assert row["new_text"] in text
        spans = _inserted_spans(page, row["new_text"])
        assert spans
        assert spans[0]["size"] == pytest.approx(10)
    finally:
        masked.close()
    assert record["verify"]["ok"] is True


def test_shipped_i9_config_has_no_text_page_raster_fallbacks(
    tmp_path: Path,
    i9_pdf: Path,
) -> None:
    raw = yaml.safe_load((EXAMPLES / "i9.yaml").read_text(encoding="utf-8"))
    raw["reference"]["pdf"] = str(i9_pdf)
    config = tmp_path / "i9.yaml"
    config.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config),
                "--input",
                str(i9_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
                "--require-page-types",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert record["verify"]["ok"] is True
    assert not any("fell back to raster" in warning for warning in record["warnings"])
    fallbacks = [
        field["name"]
        for page in record["pages"]
        for field in page["fields"]
        if field.get("raster_fallback")
    ]
    assert fallbacks == []


def test_i9_pii_boxes_keep_labels_and_original_font_sizes(
    tmp_path: Path,
    i9_pdf: Path,
) -> None:
    raw = yaml.safe_load((EXAMPLES / "i9.yaml").read_text(encoding="utf-8"))
    raw["name"] = "i9_pii_regression"
    raw["reference"]["pdf"] = str(i9_pdf)
    raw["fields"] = [
        {
            "name": "pii_date",
            "page_type": "employee",
            "page": 1,
            "kind": "text",
            "box": [536.43701171875, 58.23700714111328, 572.885009765625, 69.01300811767578],
            "generator": {"type": "date", "format": "auto"},
            "verify": True,
        },
        {
            "name": "pii_ssn",
            "page_type": "employee",
            "page": 1,
            "kind": "text",
            "box": [
                153.05332946777344,
                223.92999267578125,
                251.9466552734375,
                237.6699981689453,
            ],
            "generator": {"type": "digits", "groups": [3, 2, 4], "separator": "-"},
            "verify": True,
        },
        {
            "name": "pii_date_3",
            "page_type": "employee",
            "page": 1,
            "kind": "text",
            "box": [374.4440002441406, 356.98748779296875, 424.4840087890625, 370.72747802734375],
            "generator": {"type": "date", "format": "auto"},
            "verify": True,
        },
        {
            "name": "pii_company",
            "page_type": "employee",
            "page": 1,
            "kind": "text",
            "box": [38.69260025024414, 724.358642578125, 147.61260986328125, 738.0986328125],
            "generator": {"type": "company"},
            "verify": True,
        },
        {
            "name": "pii_address_2",
            "page_type": "employee",
            "page": 1,
            "kind": "text",
            "box": [247.82000732421875, 724.3603515625, 446.79998779296875, 738.100341796875],
            "generator": {"type": "address"},
            "verify": True,
        },
    ]
    config = tmp_path / "i9_pii_regression.yaml"
    config.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config),
                "--input",
                str(i9_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
                "--allow-unrecognized",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert not any("fell back to raster" in warning for warning in record["warnings"])
    expected_sizes = {
        "pii_date": 8,
        "pii_ssn": 10,
        "pii_date_3": 10,
        "pii_company": 10,
        "pii_address_2": 10,
    }
    for name, size in expected_sizes.items():
        row = _row(record, name)
        assert row["status"] == "replaced", name
        assert row["raster_fallback"] is False, name
        assert "\n" not in row["old_text"], name

    masked = pymupdf.open(str(out / "i9_filled.masked.pdf"))
    try:
        page = masked[0]
        text = page.get_text()
        for label in (
            "Expires",
            "Today's Date (mm/dd/yyyy)",
            "Employer's Business or Organization Name",
            "Employer's Business or Organization Address",
            "U.S. Social Security Number",
        ):
            assert label in text
        for name, size in expected_sizes.items():
            spans = _inserted_spans(page, _row(record, name)["new_text"])
            assert spans, name
            assert spans[0]["size"] == pytest.approx(size), name
    finally:
        masked.close()
    assert record["verify"]["ok"] is True
