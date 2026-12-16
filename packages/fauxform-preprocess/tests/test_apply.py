"""Applying PageTransform to PDF pages and rendered rasters."""

from __future__ import annotations

import numpy as np
import pymupdf
import pytest

from fauxform_core.config import PreprocessConfig
from fauxform_core.schemas import PageTransform
from fauxform_preprocess.transform import (
    apply_transform_to_image,
    apply_transform_to_page,
    normalize_page,
    normalized_rect,
)


def _page() -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((100, 650), "HELLO", fontsize=12)
    return doc


def _displayed_word_box(page: pymupdf.Page) -> pymupdf.Rect:
    words = page.get_text("words")
    assert words, "expected text on the normalized page"
    return pymupdf.Rect(words[0][:4]) * page.rotation_matrix


def test_normalize_page_identity() -> None:
    doc = _page()
    try:
        transform = normalize_page(doc[0], PreprocessConfig())
    finally:
        doc.close()
    assert transform.is_identity
    assert transform.source_width == 600
    assert transform.source_height == 800


def test_apply_rotation_and_crop_to_text_page() -> None:
    doc = _page()
    try:
        page = doc[0]
        original = pymupdf.Rect(page.get_text("words")[0][:4])
        transform = PageTransform(
            rotation_deg=90,
            crop_box=(50, 60, 400, 500),
            source_width=page.rect.width,
            source_height=page.rect.height,
        )
        apply_transform_to_page(page, transform)
        rect = normalized_rect(transform)
        assert page.rect.width == pytest.approx(rect.width)
        assert page.rect.height == pytest.approx(rect.height)
        assert "HELLO" in page.get_text()
        displayed = _displayed_word_box(page)
        expected = transform.map_box(list(original))
        assert displayed.x0 == pytest.approx(expected[0], abs=1.5)
        assert displayed.y0 == pytest.approx(expected[1], abs=1.5)
        assert displayed.x1 == pytest.approx(expected[2], abs=1.5)
        assert displayed.y1 == pytest.approx(expected[3], abs=1.5)
    finally:
        doc.close()


def test_apply_half_and_three_quarter_turns() -> None:
    for rotation in (180, 270):
        doc = _page()
        try:
            page = doc[0]
            original = pymupdf.Rect(page.get_text("words")[0][:4])
            crop = (400, 80, 580, 260) if rotation == 180 else (500, 400, 700, 600)
            transform = PageTransform(
                rotation_deg=rotation,
                crop_box=crop,
                source_width=page.rect.width,
                source_height=page.rect.height,
            )
            apply_transform_to_page(page, transform)
            assert page.rect.width == pytest.approx(crop[2] - crop[0])
            assert page.rect.height == pytest.approx(crop[3] - crop[1])
            assert "HELLO" in page.get_text()
            displayed = _displayed_word_box(page)
            expected = transform.map_box(list(original))
            assert displayed.x0 == pytest.approx(expected[0], abs=1.5)
            assert displayed.y0 == pytest.approx(expected[1], abs=1.5)
        finally:
            doc.close()


def test_apply_transform_with_existing_cropbox() -> None:
    doc = _page()
    try:
        page = doc[0]
        page.set_cropbox(pymupdf.Rect(40, 60, 560, 760))
        original = pymupdf.Rect(page.get_text("words")[0][:4])
        transform = PageTransform(
            rotation_deg=90,
            crop_box=(50, 10, 250, 300),
            source_width=page.rect.width,
            source_height=page.rect.height,
        )
        apply_transform_to_page(page, transform)
        assert page.rect.width == pytest.approx(200)
        assert page.rect.height == pytest.approx(290)
        assert "HELLO" in page.get_text()
        displayed = _displayed_word_box(page)
        expected = transform.map_box(list(original))
        assert displayed.x0 == pytest.approx(expected[0], abs=1.5)
        assert displayed.y0 == pytest.approx(expected[1], abs=1.5)
    finally:
        doc.close()


def test_apply_transform_to_image_rotate_crop_and_deskew() -> None:
    image = np.full((800, 600, 3), 255, dtype=np.uint8)
    image[600:650, 80:140] = 0
    transform = PageTransform(
        rotation_deg=90,
        crop_box=(10, 20, 210, 320),
        deskew_deg=0.0,
        source_width=600,
        source_height=800,
    )
    result = apply_transform_to_image(image, transform, dpi=72)
    assert result.shape[0] == 300
    assert result.shape[1] == 200
    # The marker rotates clockwise and remains inside the cropped frame.
    dark = np.argwhere(result.mean(axis=2) < 10)
    assert dark.size > 0
    assert 40 < dark[:, 0].mean() < 160
    assert 100 < dark[:, 1].mean() < 200
