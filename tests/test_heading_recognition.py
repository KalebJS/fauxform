"""Visible-heading and page-label recognition for notes continuations."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import yaml

from formmask_core import load_config
from formmask_core.config import RecognitionConfig
from formmask_ocr import OcrLine, OcrPage
from formmask_pipeline import page_heading, recognize_path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "notes" / "notes.yaml"


def _write_config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _notes_recognition() -> RecognitionConfig:
    return RecognitionConfig(
        ocr="never",
        labels={
            "summary": ["Account summary"],
            "transactions": ["Transactions"],
            "notes": ["Notes", "Additional information"],
            "signature": ["Authorization"],
            "attachment": ["Attachment"],
        },
        layout_fallback=False,
    )


def test_page_heading_keeps_only_the_top_band() -> None:
    ocr = OcrPage(
        page=1,
        width=612,
        height=792,
        text="FORM NP-1\nNotes (continued)\nPrepared by:\nFollow-up notes",
        lines=[
            OcrLine("FORM NP-1", [72, 36, 180, 56]),
            OcrLine("Notes (continued)", [72, 60, 240, 80]),
            OcrLine("Prepared by:", [72, 84, 180, 104]),
            OcrLine("Follow-up notes", [72, 400, 220, 420]),
        ],
    )

    assert page_heading(ocr) == "FORM NP-1\nNotes (continued)\nPrepared by:"


def test_heading_aliases_route_notes_continuations(
    notes_headers_pdf: Path,
) -> None:
    config = load_config(EXAMPLE)
    config.recognition = _notes_recognition()

    outcome = recognize_path(config, notes_headers_pdf)

    assert [outcome.matches[page].page_type for page in range(1, 8)] == [
        "summary",
        "transactions",
        "notes",
        "notes",
        "notes",
        "signature",
        "attachment",
    ]
    assert [outcome.matches[page].method for page in range(1, 8)] == [
        "heading",
    ] * 7
    assert outcome.matches[3].confidence == 0.85
    assert outcome.matches[4].confidence == 0.8


def test_body_text_mention_does_not_trigger_heading(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    input_pdf = tmp_path / "body_text.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 400), "Follow-up notes are attached.", fontsize=12)
    doc.save(str(input_pdf))
    doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "body-text",
            "reference": {
                "pdf": str(notes_base_pdf),
                "dpi": 150,
                "pages": {"summary": 1, "notes": 3},
            },
            "recognition": {
                "ocr": "never",
                "labels": {"notes": ["Notes"], "summary": ["Account summary"]},
                "sequence": [],
                "layout_fallback": False,
            },
            "fields": [],
        },
    )
    config = load_config(config_path)

    outcome = recognize_path(config, input_pdf)

    assert outcome.matches[1].page_type is None
    assert outcome.matches[1].method == "unmatched"


def test_page_label_prefix_recognizes_notes_continued(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    input_pdf = tmp_path / "labelled.pdf"
    doc = pymupdf.open()
    doc.new_page(width=612, height=792)
    doc.set_page_labels(
        [{"startpage": 0, "prefix": "notes continued", "firstpagenum": 1}]
    )
    doc.save(str(input_pdf))
    doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "page-label",
            "reference": {
                "pdf": str(notes_base_pdf),
                "dpi": 150,
                "pages": {"summary": 1, "notes": 3},
            },
            "recognition": {
                "ocr": "never",
                "sequence": [],
                "layout_fallback": False,
            },
            "fields": [],
        },
    )
    config = load_config(config_path)

    outcome = recognize_path(config, input_pdf)

    assert outcome.matches[1].page_type == "notes"
    assert outcome.matches[1].method == "label"
    assert outcome.matches[1].confidence == 0.8
