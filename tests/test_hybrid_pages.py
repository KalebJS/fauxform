"""Hybrid text/image pages: visible ink must be masked, not only OCR text."""

from __future__ import annotations

import io
import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import yaml
from PIL import Image, ImageDraw

from fauxform_cli import main as cli_main
from fauxform_masking import MaskedDocument, PageMaskResult, verify_document

BOX = [90.0, 85.0, 275.0, 145.0]
VISIBLE_TEXT = "SECRET 1234"
OCR_TEXT_OFFSET = (115.0, 125.0)


def _make_hybrid_pdf(path: Path, *, region: bool = False) -> None:
    image = Image.new("RGB", (612, 792), (255, 240, 240))
    draw = ImageDraw.Draw(image)
    if region:
        draw.rectangle([100, 100, 250, 130], fill=(0, 0, 0))
    else:
        draw.text((105, 105), VISIBLE_TEXT, fill=(0, 0, 0))

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page.insert_image(page.rect, stream=buffer.getvalue())
    # Searchable-scan shape: the text layer is invisible and may not match the
    # visible scan ink exactly.
    page.insert_text(OCR_TEXT_OFFSET, "SIGNATURE" if region else VISIBLE_TEXT, fontsize=12, render_mode=3)
    doc.save(str(path))
    doc.close()


def _make_small_image_hybrid_pdf(path: Path) -> None:
    """A text page with a small sticker/photo holding the visible PII.

    The image covers well under the 25% page-wide threshold, so only a
    box-local overlap check can notice that visible ink needs masking.
    """
    image = Image.new("RGB", (220, 90), (255, 240, 240))
    draw = ImageDraw.Draw(image)
    draw.text((10, 30), VISIBLE_TEXT, fill=(0, 0, 0))

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((50, 50), "Hybrid form", fontsize=12)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page.insert_image(pymupdf.Rect(80, 80, 300, 170), stream=buffer.getvalue())
    # Invisible OCR text over the sticker.
    page.insert_text(OCR_TEXT_OFFSET, VISIBLE_TEXT, fontsize=12, render_mode=3)
    doc.save(str(path))
    doc.close()


def _write_config(tmp_path: Path, pdf: Path, kind: str) -> Path:
    field = {
        "name": "signature" if kind == "region" else "secret",
        "page_type": "page_1",
        "page": 1,
        "kind": kind,
        "box": BOX,
        "generator": {"type": "blank"} if kind == "region" else {"type": "person_name"},
        "verify": True,
    }
    config = {
        "version": 2,
        "name": "hybrid",
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
        "recognition": {"ocr": "never"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [field],
    }
    path = tmp_path / f"{kind}.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def _render(path: Path, dpi: int = 150) -> np.ndarray:
    doc = pymupdf.open(str(path))
    try:
        pix = doc[0].get_pixmap(dpi=dpi)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
    finally:
        doc.close()


def _box_px(box: list[float], dpi: int = 150) -> tuple[int, int, int, int]:
    return tuple(int(value * dpi / 72.0) for value in box)  # type: ignore[return-value]


def _old_ink_changed(in_img: np.ndarray, out_img: np.ndarray) -> float:
    x0, y0, x1, y1 = _box_px(BOX)
    old = in_img[y0:y1, x0:x1]
    new = out_img[y0:y1, x0:x1]
    gray = cv2.cvtColor(old, cv2.COLOR_RGB2GRAY)
    paper = int(np.median(gray))
    ink = (paper - gray.astype(np.int16)) > 45
    ink[ink.mean(axis=1) > 0.75, :] = False
    if not np.any(ink):
        return 0.0
    diff = np.abs(old.astype(np.int16) - new.astype(np.int16)).max(axis=2)
    return float((diff[ink] > 12).mean())


def test_region_mask_keeps_full_page_background_image(tmp_path: Path) -> None:
    pdf = tmp_path / "hybrid_region.pdf"
    _make_hybrid_pdf(pdf, region=True)
    config = _write_config(tmp_path, pdf, "region")
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )

    before = _render(pdf, dpi=100)
    after = _render(out / "hybrid_region.masked.pdf", dpi=100)
    # Page corners outside the field must retain the scanned background.
    for x, y in ((10, 10), (500, 500)):
        assert np.array_equal(before[y, x], after[y, x])

    doc = pymupdf.open(str(out / "hybrid_region.masked.pdf"))
    try:
        assert doc[0].get_images(full=True), "the full-page background image was removed"
    finally:
        doc.close()

    record = json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["verify"]["ok"] is True


def test_hybrid_text_field_removes_visible_ink(tmp_path: Path) -> None:
    pdf = tmp_path / "hybrid_text.pdf"
    _make_hybrid_pdf(pdf)
    config = _write_config(tmp_path, pdf, "text")
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "2"]
        )
        == 0
    )

    before = _render(pdf)
    after = _render(out / "hybrid_text.masked.pdf")
    assert _old_ink_changed(before, after) > 0.5

    doc = pymupdf.open(str(out / "hybrid_text.masked.pdf"))
    try:
        text = doc[0].get_text()
    finally:
        doc.close()
    assert VISIBLE_TEXT not in text
    record = json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["fields"][0]["new_text"] in text
    assert record["verify"]["ok"] is True


def test_verify_fails_when_visible_ink_survives(tmp_path: Path) -> None:
    pdf = tmp_path / "hybrid_in.pdf"
    _make_hybrid_pdf(pdf)
    bad = tmp_path / "hybrid_bad.pdf"

    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
        # Remove only the invisible OCR text, leaving the visible scan ink.
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        doc.save(str(bad))
    finally:
        doc.close()

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "secret",
                "kind": "text",
                "box_target": list(BOX),
                "old_text": VISIBLE_TEXT,
                "new_text": "Replacement Name",
                "status": "replaced",
                "verify": True,
                "image_backed": True,
            }
        ],
    )

    report = verify_document(pdf, bad, masked, 1)
    assert report.ok is False
    assert report.pages[1]["status"] == "verification-failed"
    assert report.pages[1]["fields_failed"] == 1
    assert any("visible ink" in warning for warning in report.warnings)


def test_verify_fails_when_region_ink_is_unchanged(tmp_path: Path) -> None:
    pdf = tmp_path / "hybrid_region_in.pdf"
    _make_hybrid_pdf(pdf, region=True)
    output = tmp_path / "hybrid_region_bad.pdf"
    output.write_bytes(pdf.read_bytes())

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "signature",
                "kind": "region",
                "box_target": list(BOX),
                "old_text": "",
                "new_text": "",
                "status": "erased",
                "verify": True,
                "visible_patch": True,
            }
        ],
    )

    report = verify_document(pdf, output, masked, 1)
    assert report.ok is False
    assert report.pages[1]["fields_failed"] == 1
    assert any("visible ink" in warning for warning in report.warnings)


def test_small_image_in_field_box_gets_local_patch(tmp_path: Path) -> None:
    pdf = tmp_path / "small_sticker.pdf"
    _make_small_image_hybrid_pdf(pdf)
    config = _write_config(tmp_path, pdf, "text")
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "3"]
        )
        == 0
    )

    before = _render(pdf)
    after = _render(out / "small_sticker.masked.pdf")
    assert _old_ink_changed(before, after) > 0.5
    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["fields"][0]["image_backed"] is True
    assert record["fields"][0]["visible_patch"] is True
    assert record["verify"]["ok"] is True


def test_verify_checks_image_overlap_below_page_threshold(tmp_path: Path) -> None:
    pdf = tmp_path / "small_sticker_in.pdf"
    _make_small_image_hybrid_pdf(pdf)
    bad = tmp_path / "small_sticker_bad.pdf"

    doc = pymupdf.open(str(pdf))
    try:
        page = doc[0]
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
        # Remove only the invisible OCR text, leaving visible sticker ink.
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        doc.save(str(bad))
    finally:
        doc.close()

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "secret",
                "kind": "text",
                "box_target": list(BOX),
                "old_text": VISIBLE_TEXT,
                "new_text": "Replacement Name",
                "status": "replaced",
                "verify": True,
            }
        ],
    )

    report = verify_document(pdf, bad, masked, 1)
    assert report.ok is False
    assert report.pages[1]["status"] == "verification-failed"
    assert any("visible ink" in warning for warning in report.warnings)


def _make_hybrid_pdf_with_vertical_rule(path: Path) -> None:
    image = Image.new("RGB", (612, 792), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    # A column border inside the field box, part of the background image.
    draw.line([(200, 40), (200, 350)], fill=(0, 0, 0), width=2)
    draw.text((105, 105), VISIBLE_TEXT, fill=(0, 0, 0))

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page.insert_image(page.rect, stream=buffer.getvalue())
    page.insert_text(OCR_TEXT_OFFSET, VISIBLE_TEXT, fontsize=12, render_mode=3)
    doc.save(str(path))
    doc.close()


def test_background_image_text_patch_keeps_vertical_rule(tmp_path: Path) -> None:
    pdf = tmp_path / "hybrid_rule.pdf"
    _make_hybrid_pdf_with_vertical_rule(pdf)
    config = _write_config(tmp_path, pdf, "text")
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "4"]
        )
        == 0
    )

    after = _render(out / "hybrid_rule.masked.pdf", dpi=150)
    x = int(200 * 150 / 72.0)
    y0 = int(90 * 150 / 72.0)
    y1 = int(140 * 150 / 72.0)
    # The column border passing through the field must survive the patch.
    column = after[y0:y1, x - 2 : x + 6].mean(axis=(0, 2))
    assert column.min() < 120, "vertical rule was erased by the field patch"

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["verify"]["ok"] is True
