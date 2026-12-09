"""Content crop detection for text and raster pages."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from formmask_preprocess.crop import analyze_crop, detect_content_box


def _text_page(path: Path) -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((60, 60), "TOP LEFT", fontsize=14)
    page.insert_text((450, 740), "BOTTOM RIGHT", fontsize=14)
    page.draw_line((60, 400), (540, 400), width=1)
    doc.save(str(path))
    doc.close()
    return pymupdf.open(str(path))


def _raster_page(path: Path) -> pymupdf.Document:
    image = np.full((800, 600, 3), 255, dtype=np.uint8)
    image[80:720, 60:540] = 0
    bio = io.BytesIO()
    Image.fromarray(image).save(bio, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_image(page.rect, stream=bio.getvalue())
    doc.save(str(path))
    doc.close()
    return pymupdf.open(str(path))


def test_text_content_box_is_returned_with_margin(tmp_path) -> None:
    doc = _text_page(tmp_path / "text.pdf")
    try:
        box = detect_content_box(doc[0], margin_pt=6)
        assert box is not None
        assert box[0] <= 60 and box[1] <= 60
        assert box[2] >= 450 and box[3] >= 740
        assert box[0] >= 0 and box[1] >= 0
        assert box[2] <= 600 and box[3] <= 800
        result = analyze_crop(doc[0], margin_pt=6)
        assert result.method == "text-bounds"
        assert 0.2 < result.coverage < 1.0
    finally:
        doc.close()


def test_raster_content_box_is_returned(tmp_path) -> None:
    doc = _raster_page(tmp_path / "raster.pdf")
    try:
        box = detect_content_box(doc[0], margin_pt=4)
        assert box is not None
        assert box[0] <= 60 and box[1] <= 80
        assert box[2] >= 540 and box[3] >= 720
        result = analyze_crop(doc[0], margin_pt=4)
        assert result.method == "raster-ink"
    finally:
        doc.close()


def test_blank_page_has_no_crop(tmp_path) -> None:
    doc = pymupdf.open()
    doc.new_page(width=600, height=800)
    path = tmp_path / "blank.pdf"
    doc.save(str(path))
    doc.close()

    doc = pymupdf.open(str(path))
    try:
        assert detect_content_box(doc[0]) is None
        assert analyze_crop(doc[0]).method == "empty"
    finally:
        doc.close()


def test_tiny_content_is_rejected(tmp_path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((50, 50), "SMALL", fontsize=10)
    path = tmp_path / "small.pdf"
    doc.save(str(path))
    doc.close()

    doc = pymupdf.open(str(path))
    try:
        result = analyze_crop(doc[0])
        assert result.box is None
        assert result.method == "rejected"
        assert result.warning is not None
    finally:
        doc.close()
