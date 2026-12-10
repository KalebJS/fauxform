"""Perspective detection and application to raster pages."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from formmask_core import PageTransform, load_config, page_to_numpy
from formmask_core.config import PreprocessConfig
from formmask_preprocess import (
    apply_transform_to_image,
    detect_page_quad,
    preprocess_page,
)

QUAD = [80.0, 60.0, 520.0, 100.0, 560.0, 740.0, 40.0, 700.0]


def _page_image() -> np.ndarray:
    image = np.full((800, 600, 3), 50, np.uint8)
    polygon = np.array([[80, 60], [520, 100], [560, 740], [40, 700]], np.int32)
    cv2.fillConvexPoly(image, polygon, (250, 250, 250))
    return image


def _raster_pdf(path: Path, image: np.ndarray) -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    assert ok
    page.insert_image(page.rect, stream=encoded.tobytes())
    doc.save(str(path))
    return doc


def test_detect_page_quad_finds_a_synthetic_page() -> None:
    result = detect_page_quad(_page_image(), dpi=100)

    assert result.method == "auto"
    assert result.quad is not None
    assert result.confidence > 0.35
    assert result.warning is None


def test_manual_quad_is_applied_to_the_transform(tmp_path: Path) -> None:
    doc = _raster_pdf(tmp_path / "scan.pdf", _page_image())
    try:
        result = preprocess_page(
            doc[0],
            PreprocessConfig(
                auto_rotate=False,
                crop="off",
                deskew="off",
                perspective_quad=QUAD,
            ),
            dpi=100,
        )
    finally:
        doc.close()

    assert result.perspective.method == "manual"
    assert result.perspective.quad is not None
    assert result.transform.perspective_quad == result.perspective.quad
    assert result.raster is True  # the fixture is image-only

    page = pymupdf.open(str(tmp_path / "scan.pdf"))[0]
    try:
        image = page_to_numpy(page, dpi=100)
        warped = apply_transform_to_image(image, result.transform, dpi=100)
    finally:
        page.parent.close()
    assert warped.shape[1] == pytest.approx(round(600 * 100 / 72), abs=2)
    assert warped.shape[0] == pytest.approx(round(800 * 100 / 72), abs=2)


def test_auto_detection_enters_the_transform(tmp_path: Path) -> None:
    doc = _raster_pdf(tmp_path / "scan.pdf", _page_image())
    try:
        result = preprocess_page(
            doc[0],
            PreprocessConfig(
                auto_rotate=False,
                crop="off",
                deskew="off",
                perspective=True,
            ),
            dpi=100,
        )
    finally:
        doc.close()

    assert result.perspective.method == "auto"
    assert result.perspective.quad is not None
    assert result.transform.perspective_quad == result.perspective.quad


def test_auto_detection_is_off_by_default(tmp_path: Path) -> None:
    doc = _raster_pdf(tmp_path / "scan.pdf", _page_image())
    try:
        result = preprocess_page(
            doc[0],
            PreprocessConfig(auto_rotate=False, crop="off", deskew="off"),
            dpi=100,
        )
    finally:
        doc.close()

    assert result.perspective.method == "off"
    assert result.transform.perspective_quad is None


def test_text_pages_skip_perspective(tmp_path: Path) -> None:
    path = tmp_path / "text.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 72), "Account summary", fontsize=12)
    doc.save(str(path))
    doc.close()

    doc = pymupdf.open(str(path))
    try:
        result = preprocess_page(
            doc[0],
            PreprocessConfig(
                auto_rotate=False,
                crop="off",
                deskew="off",
                perspective=True,
            ),
            dpi=100,
        )
    finally:
        doc.close()

    assert result.perspective.method == "text-layer"
    assert result.transform.perspective_quad is None
    assert any("text-layer" in warning for warning in result.warnings)


def test_invalid_manual_quad_warns_and_leaves_geometry(tmp_path: Path) -> None:
    doc = _raster_pdf(tmp_path / "scan.pdf", _page_image())
    try:
        result = preprocess_page(
            doc[0],
            PreprocessConfig(
                auto_rotate=False,
                crop="off",
                deskew="off",
                perspective_quad=[10, 10, 10, 10, 10, 10, 10, 10],
            ),
            dpi=100,
        )
    finally:
        doc.close()

    assert result.transform.perspective_quad is None
    assert any("invalid perspective_quad" in warning for warning in result.warnings)


def test_config_parses_and_validates_perspective_quad(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        "\n".join(
            [
                "version: 2",
                "name: perspective",
                "reference: {pdf: form.pdf, dpi: 150, pages: {page_1: 1}}",
                "preprocess:",
                "  perspective: true",
                "  perspective_quad: [80, 60, 520, 100, 560, 740, 40, 700]",
                "fields: []",
            ]
        ),
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.preprocess.perspective is True
    assert config.preprocess.perspective_quad == QUAD

    path.write_text(
        "\n".join(
            [
                "version: 2",
                "name: bad",
                "reference: {pdf: form.pdf, dpi: 150, pages: {page_1: 1}}",
                "preprocess:",
                "  perspective_quad: [1, 2, 3]",
                "fields: []",
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="perspective_quad"):
        load_config(path)


def test_transform_from_dict_round_trips_perspective() -> None:
    transform = PageTransform(
        source_width=600,
        source_height=800,
        perspective_quad=tuple(QUAD),
    )
    restored = PageTransform.from_dict(transform.to_dict())
    assert restored.perspective_quad == transform.perspective_quad
