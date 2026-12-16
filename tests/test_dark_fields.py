"""Dark or ink-heavy fields must be masked and verified."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pymupdf
import yaml
from PIL import Image, ImageDraw

from fauxform_cli import main as cli_main
from fauxform_masking import MaskedDocument, PageMaskResult, verify_document

PAGE_SIZE = (612, 792)
DARK_BOX = [150.0, 150.0, 360.0, 360.0]
STICKER_BOX = [90.0, 85.0, 300.0, 180.0]
VISIBLE_TEXT = "SECRET 1234"


def _write_config(
    path: Path,
    pdf: Path,
    fields: list[dict],
) -> Path:
    config = {
        "version": 2,
        "name": path.stem,
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
        "recognition": {"ocr": "never"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": fields,
    }
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def _manifest(out_dir: Path) -> dict:
    return json.loads(
        (out_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )


def _render(path: Path, box: list[float] | None = None, dpi: int = 150) -> np.ndarray:
    doc = pymupdf.open(str(path))
    try:
        clip = pymupdf.Rect(box) if box is not None else None
        pix = doc[0].get_pixmap(dpi=dpi, clip=clip)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
    finally:
        doc.close()


def _image_pdf(path: Path, image: Image.Image) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_SIZE[0], height=PAGE_SIZE[1])
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page.insert_image(page.rect, stream=buffer.getvalue())
    doc.save(str(path))
    doc.close()


def _dark_block_pdf(path: Path) -> None:
    image = Image.new("RGB", PAGE_SIZE, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle(DARK_BOX, fill=(5, 5, 5))
    _image_pdf(path, image)


def _dark_sticker_pdf(path: Path, *, ocr_outside: bool = True) -> None:
    image = Image.new("RGB", PAGE_SIZE, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle(STICKER_BOX, fill=(5, 5, 5))
    draw.text((STICKER_BOX[0] + 15, STICKER_BOX[1] + 30), VISIBLE_TEXT, fill=(255, 255, 255))

    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_SIZE[0], height=PAGE_SIZE[1])
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    page.insert_image(page.rect, stream=buffer.getvalue())
    if ocr_outside:
        # Invisible OCR text deliberately outside the field box so only the
        # visible sticker pixels can be checked.
        page.insert_text((380, 70), VISIBLE_TEXT, fontsize=12, render_mode=3)
    doc.save(str(path))
    doc.close()


def test_region_over_solid_dark_block_is_masked(tmp_path: Path) -> None:
    pdf = tmp_path / "dark_block.pdf"
    _dark_block_pdf(pdf)
    config = _write_config(
        tmp_path / "dark_block.yaml",
        pdf,
        [
            {
                "name": "block",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": DARK_BOX,
                "generator": {"type": "blank"},
                "verify": True,
            }
        ],
    )

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )

    record = _manifest(out)
    assert record["fields"][0]["status"] == "erased"
    assert record["verify"]["ok"] is True

    after = _render(out / "dark_block.masked.pdf", box=DARK_BOX, dpi=150)
    center = after[after.shape[0] // 2 - 5 : after.shape[0] // 2 + 5,
                   after.shape[1] // 2 - 5 : after.shape[1] // 2 + 5]
    assert float(center.mean()) > 200, (
        f"near-black field survived masking: center mean {center.mean():.1f}"
    )


def test_white_text_on_dark_sticker_is_masked(tmp_path: Path) -> None:
    pdf = tmp_path / "dark_sticker.pdf"
    _dark_sticker_pdf(pdf)
    config = _write_config(
        tmp_path / "dark_sticker.yaml",
        pdf,
        [
            {
                "name": "sticker",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": STICKER_BOX,
                "generator": {"type": "person_name"},
                "verify": True,
            }
        ],
    )

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )

    record = _manifest(out)
    assert record["fields"][0]["status"] == "replaced-raster"
    assert record["verify"]["ok"] is True

    after = _render(out / "dark_sticker.masked.pdf", box=STICKER_BOX, dpi=150)
    # The sticker is gone and replaced by paper; only the black replacement
    # text should remain.
    gray = after.mean(axis=2)
    assert float(gray.mean()) > 200, (
        f"dark sticker survived masking: mean {gray.mean():.1f}"
    )
    assert float((gray < 50).mean()) < 0.25, (
        "most of the box is still dark after masking"
    )


def test_verify_fails_when_dark_region_is_unchanged(tmp_path: Path) -> None:
    pdf = tmp_path / "dark_block_in.pdf"
    _dark_block_pdf(pdf)

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "block",
                "kind": "region",
                "box_target": list(DARK_BOX),
                "old_text": "",
                "new_text": "",
                "status": "erased",
                "verify": True,
                "visible_patch": True,
            }
        ],
    )

    report = verify_document(pdf, pdf, masked, 1)
    assert report.ok is False
    assert report.pages[1]["fields_failed"] == 1
    assert any("visible ink" in warning for warning in report.warnings)


def test_verify_fails_when_dark_sticker_is_unchanged(tmp_path: Path) -> None:
    pdf = tmp_path / "dark_sticker_in.pdf"
    _dark_sticker_pdf(pdf)

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "sticker",
                "kind": "text",
                "box_target": list(STICKER_BOX),
                "old_text": "",
                "new_text": "Replacement Name",
                "status": "replaced-raster",
                "verify": True,
                "image_backed": True,
                "visible_patch": True,
            }
        ],
    )

    report = verify_document(pdf, pdf, masked, 1)
    assert report.ok is False
    assert report.pages[1]["fields_failed"] == 1
    assert any("visible ink" in warning for warning in report.warnings)
