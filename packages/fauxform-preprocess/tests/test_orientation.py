"""Orientation detection from native text direction and OSD parsing."""

from __future__ import annotations

import pymupdf

from fauxform_preprocess.orientation import (
    _parse_osd,
    analyze_orientation,
    detect_orientation,
)


def _page_with_text(tmp_path, rotation: int = 0, page_rotation: int = 0) -> pymupdf.Document:
    path = tmp_path / f"orientation-{rotation}-{page_rotation}.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((100, 100), "HELLO FORM WORLD", fontsize=14, rotate=rotation)
    if page_rotation:
        page.set_rotation(page_rotation)
    doc.save(str(path))
    doc.close()
    return pymupdf.open(str(path))


def test_horizontal_text_needs_no_rotation(tmp_path) -> None:
    doc = _page_with_text(tmp_path)
    try:
        result = analyze_orientation(doc[0])
        assert result.rotation_deg == 0
        assert result.method == "text-direction"
        assert result.confidence == 1.0
        assert detect_orientation(doc[0]) == 0
    finally:
        doc.close()


def test_rotated_text_reports_clockwise_correction(tmp_path) -> None:
    for content_rotation, expected in ((90, 90), (180, 180), (270, 270)):
        doc = _page_with_text(tmp_path, rotation=content_rotation)
        try:
            assert analyze_orientation(doc[0]).rotation_deg == expected
        finally:
            doc.close()


def test_existing_page_rotation_is_composed(tmp_path) -> None:
    doc = _page_with_text(tmp_path, page_rotation=90)
    try:
        # Content is horizontal in the unrotated frame; /Rotate 90 turns it
        # sideways on screen, so a 270-degree clockwise correction is needed.
        assert analyze_orientation(doc[0]).rotation_deg == 270
    finally:
        doc.close()


def test_tesseract_osd_parser() -> None:
    parsed = _parse_osd(
        "Page number: 0\nOrientation in degrees: 90\n"
        "Rotate: 270\nOrientation confidence: 8.34\nScript: Latin\n"
    )
    assert parsed == (270, 8.34)
    assert _parse_osd("no rotate here") is None
