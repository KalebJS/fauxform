"""Scaffold test: identity preprocessing preserves page geometry."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from formmask_core.config import PreprocessConfig
from formmask_preprocess import IdentityPreprocessor, normalize_page


def test_identity_preprocessor_returns_identity_transform(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    doc = pymupdf.open()
    doc.new_page(width=612, height=792)
    doc.save(str(pdf))
    doc.close()

    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        transform = IdentityPreprocessor().normalize(page, PreprocessConfig())
        assert transform.is_identity
        assert transform.source_width == 612
        assert transform.source_height == 792
        assert transform.map_point(10, 20) == (10.0, 20.0)
        assert transform.map_box([1, 2, 3, 4]) == [1.0, 2.0, 3.0, 4.0]

        assert normalize_page(page, PreprocessConfig()).is_identity
    finally:
        doc.close()
