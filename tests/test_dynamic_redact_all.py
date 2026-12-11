"""End-to-end dynamic ``redact_all``, bars, fallback and fail-closed guards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import numpy as np
import pymupdf
import yaml
from test_multipage import _read_manifest

from formmask_cli import main as cli_main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "notes" / "notes.yaml"

FIVE_PAGE_TYPES = ["summary", "transactions", "notes", "signature", "attachment"]
SEVEN_PAGE_TYPES = [
    "summary",
    "transactions",
    "notes",
    "notes",
    "notes",
    "signature",
    "attachment",
]


def _variant_config(tmp_path: Path, mutate: Callable[[dict], None]) -> Path:
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    mutate(raw)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def _run(
    tmp_path: Path,
    pdf: Path,
    *,
    config: Path = EXAMPLE,
    extra: list[str] | None = None,
) -> tuple[int, dict, Path]:
    out = tmp_path / "out"
    code = cli_main(
        [
            "run",
            "--config",
            str(config),
            "--input",
            str(pdf),
            "--out",
            str(out),
            "--seed",
            "7",
            *(extra or []),
        ]
    )
    return code, _read_manifest(out), out


def _page_rgb(pdf: Path, page_index: int, dpi: int = 72) -> np.ndarray:
    doc = pymupdf.open(str(pdf))
    try:
        pix = doc[page_index].get_pixmap(dpi=dpi)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
    finally:
        doc.close()


def _rasterize_page(source: Path, target: Path, page_index: int, dpi: int = 200) -> None:
    source_doc = pymupdf.open(str(source))
    output_doc = pymupdf.open()
    try:
        page = source_doc[page_index]
        pix = page.get_pixmap(dpi=dpi)
        raster = output_doc.new_page(width=page.rect.width, height=page.rect.height)
        raster.insert_image(page.rect, pixmap=pix)
        output_doc.save(str(target))
    finally:
        output_doc.close()
        source_doc.close()


def _assert_black(image: np.ndarray, x: int, y: int) -> None:
    assert (image[y, x] < 20).all(), f"pixel ({x}, {y}) is {image[y, x].tolist()}"


def _field(record: dict, name: str, page: int | None = None) -> dict:
    return next(
        row
        for row in record["fields"]
        if row["name"] == name and (page is None or row["page"] == page)
    )


def test_redact_all_notes_base(tmp_path: Path, notes_base_pdf: Path) -> None:
    code, record, out = _run(tmp_path, notes_base_pdf)

    assert code == 0
    assert record["verify"]["ok"] is True
    assert [page["page_type"] for page in record["pages"]] == FIVE_PAGE_TYPES
    assert record["pages"][0]["parse"] is None

    parsed = record["pages"][2]["parse"]
    assert parsed["mode"] == "dynamic"
    assert parsed["action"] == "redact_all"
    assert parsed["redaction_style"] == "bar"
    assert parsed["fallback"] is False
    assert parsed["escalated"] is False
    assert parsed["escalation_reason"] is None
    assert parsed["detections"] == 0
    assert parsed["review_required"] is False
    assert record["review_required"] is False

    bar = _field(record, "notes_redaction_p3")
    assert bar["page"] == 3
    assert bar["page_type"] == "notes"
    assert bar["kind"] == "region"
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    assert bar["pii_type"] is None
    assert bar["confidence"] is None
    assert str(bar["status"]).startswith("erased")

    # Static fields outside the region still mask normally.
    date = _field(record, "notes_date")
    assert date["redaction_style"] == "erase"
    assert date["source"] == "manual"
    assert date["status"].startswith("replaced")
    signature = _field(record, "notes_signature")
    assert signature["redaction_style"] == "erase"
    assert signature["status"].startswith("replaced")

    doc = pymupdf.open(str(out / "notes_base.masked.pdf"))
    try:
        text = doc[2].get_text()
        assert "FORM NP-1" in text
        assert "Notes" in text
        assert "Prepared by:" in text
        assert "Date:" in text
        assert "Signature:" in text
        assert "03/15/1985" not in text
        # The printed date rule sits outside the region and must survive.
        rules = [
            drawing
            for drawing in doc[2].get_drawings()
            if 740 <= drawing["rect"].y0 <= 760 and drawing["rect"].width > 50
        ]
        assert rules
    finally:
        doc.close()

    image = _page_rgb(out / "notes_base.masked.pdf", 2)
    _assert_black(image, 306, 415)
    assert (image[80, 306] > 200).all()


def test_redact_all_erase_style_removes_without_a_bar(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    config = _variant_config(
        tmp_path,
        lambda raw: raw["parse"]["pages"]["notes"].update(
            {"redaction_style": "erase"}
        ),
    )
    code, record, out = _run(tmp_path, notes_base_pdf, config=config)

    assert code == 0
    assert record["verify"]["ok"] is True
    bar = _field(record, "notes_redaction_p3")
    assert bar["redaction_style"] == "erase"
    assert bar["source"] == "runtime_parse"
    image = _page_rgb(out / "notes_base.masked.pdf", 2)
    assert (image[415, 306] > 180).all()


def test_redact_all_notes_long_bars_every_notes_page(
    tmp_path: Path,
    notes_long_pdf: Path,
) -> None:
    code, record, out = _run(tmp_path, notes_long_pdf)

    assert code == 0
    assert record["verify"]["ok"] is True
    assert [page["page_type"] for page in record["pages"]] == SEVEN_PAGE_TYPES
    bars = [
        row
        for row in record["fields"]
        if row["source"] == "runtime_parse" and row["kind"] == "region"
    ]
    assert [(row["name"], row["page"]) for row in bars] == [
        ("notes_redaction_p3", 3),
        ("notes_redaction_p4", 4),
        ("notes_redaction_p5", 5),
    ]
    assert all(row["redaction_style"] == "bar" for row in bars)
    # Pinned static fields stay on the first notes page; the bar still follows
    # every continuation page.
    assert [row["page"] for row in record["fields"] if row["name"] == "notes_date"] == [3]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "notes_signature"
    ] == [3]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "notes_prepared_by"
    ] == [3, 4, 5]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "signature_signer"
    ] == [6]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "attachment_reference"
    ] == [7]

    pdf = out / "notes_long.masked.pdf"
    for page_index in (2, 3, 4):
        _assert_black(_page_rgb(pdf, page_index), 306, 415)


def test_redact_all_text_layer_removes_the_notes_body(
    tmp_path: Path,
    notes_text_pdf: Path,
) -> None:
    code, record, out = _run(tmp_path, notes_text_pdf)

    assert code == 0
    assert record["verify"]["ok"] is True
    doc = pymupdf.open(str(out / "notes_text.masked.pdf"))
    try:
        text = doc[2].get_text()
        assert "Notes" in text
        assert "Dana Brooks" not in text
        assert "987-65-4321" not in text
        assert "dana.brooks@example.com" not in text
    finally:
        doc.close()
    _assert_black(_page_rgb(out / "notes_text.masked.pdf", 2), 306, 415)


def test_static_field_inside_the_region_fails_closed(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    def add_bad_field(raw: dict) -> None:
        raw["fields"].append(
            {
                "name": "bad_note",
                "page_type": "notes",
                "kind": "blank",
                "box": [100, 100, 200, 120],
                "generator": {"type": "blank"},
            }
        )

    config = _variant_config(tmp_path, add_bad_field)
    code, record, _out = _run(tmp_path, notes_base_pdf, config=config)

    assert code != 0
    assert record["status"] == "error"
    assert "bad_note" in record["error"]
    assert "dynamic parse region" in record["error"]


def test_bad_registration_for_a_configured_region_fails_closed(
    tmp_path: Path,
) -> None:
    blank = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    try:
        doc.new_page(width=612, height=792)
        doc.save(str(blank))
    finally:
        doc.close()

    config = tmp_path / "bad-registration.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "bad-registration",
                "reference": {
                    "pdf": "samples/generated/notes_base.pdf",
                    "dpi": 150,
                    "pages": {"notes": 3},
                },
                "recognition": {
                    "ocr": "never",
                    "page_map": {1: "notes"},
                    "layout_fallback": False,
                },
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "parse": {
                    "pages": {
                        "notes": {
                            "mode": "dynamic",
                            "action": "redact_all",
                            "redaction_style": "bar",
                            "region": [36, 90, 576, 740],
                        }
                    }
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    code, record, _out = _run(tmp_path, blank, config=config)

    assert code != 0
    assert record["status"] == "error"
    assert "registration quality is insufficient" in record["error"]


def test_dynamic_fallback_redacts_an_unrecognized_page(
    tmp_path: Path,
    notes_fallback_pdf: Path,
) -> None:
    config = _variant_config(
        tmp_path,
        lambda raw: raw["parse"]["fallback"].update({"mode": "dynamic"}),
    )
    code, record, out = _run(tmp_path, notes_fallback_pdf, config=config)

    assert code == 0
    assert record["verify"]["ok"] is True
    assert record["review_required"] is True
    assert [page["page_type"] for page in record["pages"]] == [*FIVE_PAGE_TYPES, None]
    fallback = record["pages"][5]
    assert fallback["status"] == "masked"
    assert fallback["parse"]["fallback"] is True
    assert fallback["parse"]["action"] == "redact_all"
    assert fallback["parse"]["review_required"] is True

    bar = _field(record, "fallback_redaction_p6")
    assert bar["page"] == 6
    assert bar["page_type"] is None
    assert bar["kind"] == "region"
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    assert bar["status"] == "erased"
    assert any("dynamic fallback" in warning for warning in record["warnings"])

    doc = pymupdf.open(str(out / "notes_fallback.masked.pdf"))
    try:
        assert doc[5].get_text().strip() == ""
    finally:
        doc.close()
    _assert_black(_page_rgb(out / "notes_fallback.masked.pdf", 5), 306, 396)


def test_redact_detected_fails_closed_until_phase_two(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    config = _variant_config(
        tmp_path,
        lambda raw: raw["parse"]["pages"]["notes"].update(
            {"action": "redact_detected"}
        ),
    )
    code, record, _out = _run(tmp_path, notes_base_pdf, config=config)

    assert code != 0
    assert record["status"] == "error"
    assert "redact_detected" in record["error"]
    assert "not implemented" in record["error"]


def test_redact_all_bar_on_an_image_only_page(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    raster = tmp_path / "notes_raster.pdf"
    _rasterize_page(notes_base_pdf, raster, 2)

    config = tmp_path / "raster.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "notes-raster",
                "reference": {
                    "pdf": str(notes_base_pdf),
                    "dpi": 150,
                    "pages": {"notes": 3},
                },
                "recognition": {
                    "ocr": "never",
                    "page_map": {1: "notes"},
                    "layout_fallback": False,
                },
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "parse": {
                    "pages": {
                        "notes": {
                            "mode": "dynamic",
                            "action": "redact_all",
                            "redaction_style": "bar",
                            "region": [36, 90, 576, 740],
                        }
                    }
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    code, record, out = _run(tmp_path, raster, config=config)

    assert code == 0
    assert record["verify"]["ok"] is True
    assert record["pages"][0]["parse"]["action"] == "redact_all"
    bar = _field(record, "notes_redaction_p1")
    assert bar["kind"] == "region"
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    assert bar["status"] == "erased"
    image = _page_rgb(out / "notes_raster.masked.pdf", 0)
    _assert_black(image, 306, 415)
    assert (image[80, 306] > 200).all()


def test_stage_mask_fallback_page_without_registration(
    tmp_path: Path,
    notes_fallback_pdf: Path,
) -> None:
    config = _variant_config(
        tmp_path,
        lambda raw: raw["parse"]["fallback"].update({"mode": "dynamic"}),
    )
    stage_out = tmp_path / "stage"
    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config),
                "--input",
                str(notes_fallback_pdf),
                "--page",
                "6",
                "--out",
                str(stage_out),
            ]
        )
        == 0
    )

    report = json.loads((stage_out / "mask_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["data"]["page_type"] is None
    assert report["data"]["registration"] is None
    assert report["data"]["parse"]["fallback"] is True
    bar = next(
        row
        for row in report["data"]["fields"]
        if row["name"] == "fallback_redaction_p6"
    )
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    output = Path(report["data"]["output"])
    assert output.exists()
    _assert_black(_page_rgb(output, 5), 306, 396)


def test_stage_mask_notes_page(tmp_path: Path, notes_base_pdf: Path) -> None:
    stage_out = tmp_path / "stage"
    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(EXAMPLE),
                "--input",
                str(notes_base_pdf),
                "--page",
                "3",
                "--out",
                str(stage_out),
            ]
        )
        == 0
    )

    report = json.loads((stage_out / "mask_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["data"]["parse"]["action"] == "redact_all"
    bar = next(
        row for row in report["data"]["fields"] if row["name"] == "notes_redaction_p3"
    )
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    output = Path(report["data"]["output"])
    assert output.exists()
    _assert_black(_page_rgb(output, 2), 306, 415)


def test_review_shows_runtime_parse_rows(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    code, record, out = _run(tmp_path, notes_base_pdf, extra=["--review"])

    assert code == 0
    assert record["verify"]["ok"] is True
    html = (out / "review.html").read_text(encoding="utf-8")
    assert "notes_redaction_p3" in html
    assert "runtime_parse/bar" in html
