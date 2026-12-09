"""PDF bookmarks route pages before sequence and layout fallbacks."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import yaml

from formmask_core import load_config
from formmask_pipeline.document import recognize_path


def _pdf(path: Path) -> None:
    doc = pymupdf.open()
    for title in ("Summary", "Transactions"):
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 72), title, fontsize=14)
    doc.set_toc([[1, "Summary - account", 1], [1, "Transactions", 2]])
    doc.save(str(path))
    doc.close()


def test_bookmarks_are_used_by_document_recognition(tmp_path: Path) -> None:
    pdf = tmp_path / "statement.pdf"
    _pdf(pdf)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "bookmarks",
                "reference": {
                    "pdf": str(pdf),
                    "dpi": 150,
                    "pages": {"summary": 1, "transactions": 2},
                },
                "recognition": {
                    "ocr": "never",
                    "layout_fallback": False,
                },
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    config = load_config(config_path)

    outcome = recognize_path(config, pdf)

    assert outcome.matches[1].page_type == "summary"
    assert outcome.matches[1].method == "bookmark"
    assert outcome.matches[2].page_type == "transactions"
    assert outcome.matches[2].method == "bookmark"
