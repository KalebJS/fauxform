"""Native text extraction and optional OCR selection."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from formmask_ocr import MissingDependency, NativeTextEngine, get_engine


def _text_pdf(path: Path, text: str = "Alice Smith") -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), text, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_native_engine_extracts_words_and_text(tmp_path: Path) -> None:
    pdf = tmp_path / "text.pdf"
    _text_pdf(pdf)

    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        result = NativeTextEngine().extract(page)
    finally:
        doc.close()

    assert result.engine == "native"
    assert result.page == 1
    assert "Alice Smith" in result.text
    assert result.words
    assert all(len(word.box) == 4 for word in result.words)


def test_get_engine_returns_native_or_a_real_optional_engine() -> None:
    assert get_engine("native").name == "native"
    try:
        engine = get_engine("tesseract")
    except MissingDependency:
        pass
    else:
        assert engine.name == "tesseract"
