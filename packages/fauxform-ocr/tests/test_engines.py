"""OCR adapter and policy tests (external engines skip when unavailable)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pymupdf
import pytest

import fauxform_ocr.engine as engine_module
from fauxform_core import page_to_numpy
from fauxform_ocr import (
    MissingDependency,
    available_engines,
    extract_text,
    get_engine,
)
from fauxform_ocr.rapidocr import RapidOcrEngine


def test_get_engine_passes_language_to_tesseract(monkeypatch) -> None:
    import fauxform_ocr.tesseract as tesseract_module  # noqa: F401

    class FakeTesseract:
        name = "tesseract"

        def __init__(self, language: str = "eng") -> None:
            self.language = language

    monkeypatch.setattr(
        "fauxform_ocr.tesseract.TesseractEngine",
        FakeTesseract,
    )
    engine = get_engine("tesseract", language="deu")
    assert engine.language == "deu"


def _text_pdf(path: Path, text: str = "Alice Smith") -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), text, fontsize=24)
    doc.save(str(path))
    doc.close()


def _image_only_pdf(path: Path, text: str = "Alice Smith") -> None:
    source = pymupdf.open()
    page = source.new_page(width=612, height=792)
    page.insert_text((72, 100), text, fontsize=32)
    pix = page.get_pixmap(dpi=200)
    raster = pymupdf.open()
    raster_page = raster.new_page(width=page.rect.width, height=page.rect.height)
    raster_page.insert_image(page.rect, pixmap=pix)
    raster.save(str(path))
    raster.close()
    source.close()


def _has_tesseract() -> bool:
    try:
        get_engine("tesseract")
    except MissingDependency:
        return False
    return True


def _has_rapidocr() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def test_available_engines_always_includes_native() -> None:
    assert "native" in available_engines()


def test_rapidocr_splits_line_boxes_into_word_boxes() -> None:
    engine = object.__new__(RapidOcrEngine)
    engine._engine = lambda _image: [
        ([[0, 0], [200, 0], [200, 20], [0, 20]], "Account 1234", 0.9)
    ]

    result = engine.extract(
        SimpleNamespace(number=0),
        image=np.zeros((100, 200, 3), np.uint8),
        dpi=72,
    )

    assert result.lines[0].box == [0.0, 0.0, 200.0, 20.0]
    assert [word.text for word in result.words] == ["Account", "1234"]
    account, number = result.words
    assert account.box == pytest.approx([0.0, 0.0, 200.0 * 7 / 12, 20.0])
    assert number.box == pytest.approx([200.0 * 8 / 12, 0.0, 200.0, 20.0])
    assert all(word.confidence == 0.9 for word in result.words)


def test_auto_uses_native_text_when_the_text_layer_is_present(tmp_path: Path) -> None:
    pdf = tmp_path / "text.pdf"
    _text_pdf(pdf)
    doc = pymupdf.open(str(pdf))
    try:
        result = extract_text(
            doc[0],
            mode="auto",
            engine="tesseract",
            min_native_chars=5,
        )
    finally:
        doc.close()
    assert result.ocr.engine == "native"
    assert result.used_ocr is False
    assert "Alice Smith" in result.ocr.text


def test_always_falls_back_with_a_warning_when_the_engine_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf = tmp_path / "text.pdf"
    _text_pdf(pdf)

    def missing_engine(kind: str, **kwargs):
        raise MissingDependency(f"{kind} is not installed")

    monkeypatch.setattr(engine_module, "get_engine", missing_engine)
    doc = pymupdf.open(str(pdf))
    try:
        result = extract_text(doc[0], mode="always", engine="tesseract")
    finally:
        doc.close()
    assert result.ocr.engine == "native"
    assert any("not installed" in warning for warning in result.warnings)


@pytest.mark.skipif(not _has_tesseract(), reason="tesseract is not installed")
def test_always_runs_tesseract_on_an_image_only_page(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _image_only_pdf(pdf)
    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        image = page_to_numpy(page, dpi=200)
        result = extract_text(
            page,
            mode="always",
            engine="tesseract",
            image=image,
            dpi=200,
        )
    finally:
        doc.close()
    assert result.ocr.engine == "tesseract"
    assert result.used_ocr is True
    assert "Alice" in result.ocr.text
    assert result.ocr.words
    assert all(len(word.box) == 4 for word in result.ocr.words)
    x0, y0, x1, y1 = result.ocr.words[0].box
    assert x0 < x1 and y0 < y1
    assert 0 <= result.ocr.words[0].confidence <= 1


@pytest.mark.skipif(not _has_tesseract(), reason="tesseract is not installed")
def test_explicit_tesseract_engine_returns_lines_and_words(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _image_only_pdf(pdf)
    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        result = get_engine("tesseract").extract(
            page,
            image=page_to_numpy(page, dpi=200),
            dpi=200,
        )
    finally:
        doc.close()
    assert result.engine == "tesseract"
    assert "Alice" in result.text
    assert result.lines
    assert result.words
    assert result.width > 0 and result.height > 0


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_rapidocr_engine_is_cached_for_the_process() -> None:
    import fauxform_ocr.engine as engine_module

    engine_module.clear_engine_cache()
    try:
        first = get_engine("rapidocr")
        second = get_engine("rapidocr")
        assert first is second
        engine_module.clear_engine_cache()
        third = get_engine("rapidocr")
        assert third is not first
    finally:
        engine_module.clear_engine_cache()


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_always_runs_rapidocr_on_an_image_only_page(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _image_only_pdf(pdf)
    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        result = extract_text(
            page,
            mode="always",
            engine="rapidocr",
            image=page_to_numpy(page, dpi=200),
            dpi=200,
        )
    finally:
        doc.close()
    assert result.ocr.engine == "rapidocr"
    assert result.used_ocr is True
    assert "Alice" in result.ocr.text
    assert result.ocr.words
    assert all(len(word.box) == 4 for word in result.ocr.words)
    x0, y0, x1, y1 = result.ocr.words[0].box
    assert x0 < x1 and y0 < y1
    assert 0 <= result.ocr.words[0].confidence <= 1
