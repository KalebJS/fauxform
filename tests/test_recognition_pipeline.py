"""End-to-end recognition: sequence, layout fallback, page maps and OCR."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
from test_multipage import _multipage_payload, _read_manifest, _write_config

from fauxform_cli import main as cli_main
from fauxform_ocr import MissingDependency, get_engine


def _rasterize(source: Path, target: Path, dpi: int = 150) -> None:
    src = pymupdf.open(str(source))
    out = pymupdf.open()
    try:
        for page in src:
            pix = page.get_pixmap(dpi=dpi)
            raster = out.new_page(width=page.rect.width, height=page.rect.height)
            raster.insert_image(page.rect, pixmap=pix)
        out.save(str(target))
    finally:
        out.close()
        src.close()


def _has_tesseract() -> bool:
    try:
        get_engine("tesseract")
    except MissingDependency:
        return False
    return True


def test_sequence_assigns_mid_sequence_repeat_end_to_end(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "rules": [],
        "sequence": [
            {"page_type": "summary"},
            {"page_type": "transactions", "repeat": True},
            {"page_type": "signature"},
        ],
        "layout_fallback": False,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert [page["recognition"]["method"] for page in record["pages"]] == [
        "sequence",
        "sequence",
        "sequence",
        "sequence",
    ]


def test_layout_fallback_classifies_image_only_pages(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    raster_pdf = tmp_path / "raster.pdf"
    _rasterize(multipage_pdf, raster_pdf)

    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "ocr": "never",
        "rules": [],
        "sequence": [],
        "layout_fallback": True,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(raster_pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert all(
        page["recognition"]["method"] == "layout" for page in record["pages"]
    )
    assert all(page["status"] == "masked" for page in record["pages"])


def test_page_map_config_and_cli_override(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"]["page_map"] = {2: "signature"}
    payload["recognition"]["layout_fallback"] = False
    config_path = _write_config(tmp_path, payload)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )
    record = _read_manifest(out)
    page_two = record["pages"][1]
    assert page_two["page_type"] == "signature"
    assert page_two["recognition"]["method"] == "override"
    assert page_two["reference_page"] == 4
    assert {row["name"] for row in page_two["fields"]} == {
        "signer_name",
        "signature_date",
        "signature",
    }

    payload["recognition"].pop("page_map", None)
    cli_config = _write_config(tmp_path, payload)
    cli_out = tmp_path / "cli-out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(cli_config),
                "--input",
                str(multipage_pdf),
                "--out",
                str(cli_out),
                "--seed",
                "1",
                "--page-map",
                "2=signature",
            ]
        )
        == 0
    )
    cli_record = _read_manifest(cli_out)
    assert cli_record["pages"][1]["recognition"]["method"] == "override"
    assert cli_record["pages"][1]["page_type"] == "signature"


def test_unknown_cli_page_map_type_exits_with_an_error(
    tmp_path: Path,
    multipage_pdf: Path,
    capsys,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"]["layout_fallback"] = False
    config_path = _write_config(tmp_path, payload)

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(tmp_path / "out"),
                "--page-map",
                "2=missing",
            ]
        )
        == 2
    )
    assert "unknown page type" in capsys.readouterr().err


@pytest.mark.skipif(not _has_tesseract(), reason="tesseract is not installed")
def test_ocr_drives_rules_on_image_only_pages(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    raster_pdf = tmp_path / "raster.pdf"
    _rasterize(multipage_pdf, raster_pdf)

    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "ocr": "auto",
        "ocr_engine": "tesseract",
        "rules": [
            {
                "page_type": "summary",
                "text_any": ["Account summary"],
                "text_none": ["Transactions"],
            },
            {"page_type": "transactions", "text_any": ["Transactions"]},
            {"page_type": "signature", "text_any": ["Authorized signer"]},
        ],
        "sequence": [
            {"page_type": "summary"},
            {"page_type": "transactions", "repeat": True},
            {"page_type": "signature"},
        ],
        "layout_fallback": False,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(raster_pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert all(page["recognition"]["method"] == "rule" for page in record["pages"])
    assert all(
        page["recognition"]["text_source"] == "tesseract"
        for page in record["pages"]
    )


def test_doctor_reports_document_sequence_assignment(
    tmp_path: Path,
    multipage_pdf: Path,
    capsys,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "rules": [],
        "sequence": [
            {"page_type": "summary"},
            {"page_type": "transactions", "repeat": True},
            {"page_type": "signature"},
        ],
        "layout_fallback": False,
    }
    config_path = _write_config(tmp_path, payload)

    assert (
        cli_main(
            [
                "doctor",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--page",
                "4",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "page 4: page_type=signature method=sequence" in output


def test_stage_locate_uses_layout_fallback_for_page_type(
    tmp_path: Path,
    multipage_pdf: Path,
    capsys,
) -> None:
    raster_pdf = tmp_path / "raster.pdf"
    _rasterize(multipage_pdf, raster_pdf)
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "ocr": "never",
        "rules": [],
        "sequence": [],
        "layout_fallback": True,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)

    assert (
        cli_main(
            [
                "stage",
                "locate",
                "--config",
                str(config_path),
                "--input",
                str(raster_pdf),
                "--page",
                "4",
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["page_type"] == "signature"
    assert result["metrics"]["resolved"] >= 1


def test_stage_mask_uses_layout_fallback_for_page_type(
    tmp_path: Path,
    multipage_pdf: Path,
    capsys,
) -> None:
    raster_pdf = tmp_path / "raster.pdf"
    _rasterize(multipage_pdf, raster_pdf)
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "ocr": "never",
        "rules": [],
        "sequence": [],
        "layout_fallback": True,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)

    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config_path),
                "--input",
                str(raster_pdf),
                "--page",
                "4",
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["page_type"] == "signature"
    assert result["metrics"]["field_count"] >= 1


def test_stage_recognize_reports_document_sequence(
    tmp_path: Path,
    multipage_pdf: Path,
    capsys,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "rules": [],
        "sequence": [
            {"page_type": "summary"},
            {"page_type": "transactions", "repeat": True},
            {"page_type": "signature"},
        ],
        "layout_fallback": False,
    }
    config_path = _write_config(tmp_path, payload)
    out = tmp_path / "stage"

    assert (
        cli_main(
            [
                "stage",
                "recognize",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--page",
                "4",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["page_type"] == "signature"
    assert result["data"]["method"] == "sequence"
    assert len(result["data"]["document"]["pages"]) == 4
