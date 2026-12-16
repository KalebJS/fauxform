"""Test 11: region redaction on text-layer page keeps crossing lines."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest
import yaml
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from fauxform_cli import main as cli_main

# PyMuPDF coordinate box (origin top-left). ReportLab draws with origin bottom-left,
# so the helper below flips y values.
BOX = [150, 300, 300, 380]  # x0, y0, x1, y1 in pt
RULE_Y = 340  # PyMuPDF y coordinate of the crossing rule
ROOT = Path(__file__).resolve().parents[1]
FORM_SRC = ROOT / "tmpcheck/form_src.pdf"
requires_form_src = pytest.mark.skipif(
    not FORM_SRC.exists(),
    reason="requires gitignored tmpcheck/form_src.pdf",
)


def _make_pdf_with_signature_rule(path: Path) -> None:
    """Text PDF with a rule crossing a signature box and strokes inside it."""
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter

    def rl(y: float) -> float:
        return height - y

    c.setFont("Helvetica", 10)
    c.drawString(72, rl(RULE_Y + 80), "Signature:")

    # Rule crosses the entire field (extends past both sides of the box).
    c.line(50, rl(RULE_Y), 400, rl(RULE_Y))

    # Signature strokes drawn fully inside the box.
    p = c.beginPath()
    p.moveTo(BOX[0] + 10, rl(RULE_Y - 10))
    p.lineTo(BOX[0] + 40, rl(RULE_Y + 15))
    p.lineTo(BOX[0] + 80, rl(RULE_Y - 5))
    p.lineTo(BOX[0] + 120, rl(RULE_Y + 10))
    c.drawPath(p)
    c.save()


def _config_for(tmp_path: Path, pdf: Path) -> Path:
    cfg = {
        "version": 2,
        "name": "region_redaction",
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "signature",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": list(BOX),
                "generator": {"type": "blank"},
                "verify": True,
            }
        ],
    }
    path = tmp_path / "region.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    return path


def test_region_keeps_crossing_rule_removes_inside_strokes(tmp_path: Path) -> None:
    pdf = tmp_path / "sig_form.pdf"
    _make_pdf_with_signature_rule(pdf)

    in_doc = pymupdf.open(str(pdf))
    in_page = in_doc[0]
    assert len(in_page.get_drawings()) >= 2
    # Before redaction there is a drawing fully inside the box.
    inside_before = [
        d for d in in_page.get_drawings()
        if d.get("rect")
        and d["rect"][0] >= BOX[0] and d["rect"][2] <= BOX[2]
        and d["rect"][1] >= BOX[1] and d["rect"][3] <= BOX[3]
    ]
    assert inside_before, "expected a signature stroke inside the box before redaction"
    in_doc.close()

    cfg = _config_for(tmp_path, pdf)
    out = tmp_path / "out"
    ret = cli_main(
        [
            "run",
            "--config",
            str(cfg),
            "--input",
            str(pdf),
            "--out",
            str(out),
            "--seed",
            "7",
        ]
    )
    assert ret == 0

    out_doc = pymupdf.open(str(out / "sig_form.masked.pdf"))
    out_page = out_doc[0]

    # Page remains a text-layer page.
    assert len(out_page.get_text().strip()) > 0

    drawings = out_page.get_drawings()
    # The crossing rule survives because it is not touched by the banded redactions.
    assert len(drawings) >= 1

    # No drawing should be fully contained inside the redaction box.
    for d in drawings:
        rect = d.get("rect")
        if rect is None:
            continue
        rx0, ry0, rx1, ry1 = rect
        if rx0 >= BOX[0] and rx1 <= BOX[2] and ry0 >= BOX[1] and ry1 <= BOX[3]:
            raise AssertionError("signature strokes inside the box were not removed")

    # At least one drawing spans the rule's full horizontal extent.
    rule_spanners = [
        d for d in drawings
        if d.get("rect") and d["rect"][0] <= 55 and d["rect"][2] >= 395
    ]
    assert rule_spanners, "crossing rule vector path was removed"

    out_doc.close()


def _ink_fraction(page: pymupdf.Page, box: list[float], dpi: int = 200) -> float:
    rect = pymupdf.Rect(box)
    pix = page.get_pixmap(clip=rect, dpi=dpi)
    img = np.array(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    paper = int(np.median(gray))
    return float(((paper - gray) > 45).mean())


@requires_form_src
def test_region_real_text_page_keeps_rule_and_text_layer(tmp_path: Path) -> None:
    """Banded redaction on the measured form_src.pdf signature box."""
    pdf = FORM_SRC
    sig_box = [226, 390, 375, 450]

    cfg = {
        "version": 2,
        "name": "region_real",
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 45, "min_anchor_score": 0.7, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "signature",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": sig_box,
                "generator": {"type": "blank"},
                "erase_graphics": "bands",
                "verify": True,
            }
        ],
    }
    cfg_path = tmp_path / "real_region.yaml"
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)

    out = tmp_path / "out"
    ret = cli_main(
        ["run", "--config", str(cfg_path), "--input", str(pdf), "--out", str(out), "--seed", "1"]
    )
    assert ret == 0

    out_doc = pymupdf.open(str(out / "form_src.masked.pdf"))
    out_page = out_doc[0]

    # Text layer survives.
    assert len(out_page.get_text()) > 100

    # No full-page raster image; any inserted patch is local to the box.
    page_rect = out_page.rect
    for img in out_page.get_images():
        for rect in out_page.get_image_rects(img[0]):
            assert rect.width < page_rect.width or rect.height < page_rect.height

    drawings = out_page.get_drawings()

    # Signature strokes (the drawing fully inside the box) are gone.
    for d in drawings:
        r = d.get("rect")
        if r is None:
            continue
        rx0, ry0, rx1, ry1 = r
        if (
            rx0 >= sig_box[0]
            and rx1 <= sig_box[2]
            and ry0 >= sig_box[1]
            and ry1 <= sig_box[3]
        ):
            raise AssertionError("signature drawing inside the box survived")

    # The signature rule at y≈425, at least 190 pt wide, still exists.
    rule_present = any(
        d.get("rect")
        and d["rect"].height < 2
        and d["rect"].width >= 190
        and abs(((d["rect"][1] + d["rect"][3]) / 2) - 425) < 2
        for d in drawings
    )
    assert rule_present, "signature rule at y=425 missing"

    # The After crop is effectively blank (ink from the thin rule keeps it < 2%).
    assert _ink_fraction(out_page, sig_box, dpi=200) < 0.02

    out_doc.close()


def test_region_erase_graphics_touched_removes_rule(tmp_path: Path) -> None:
    """erase_graphics=touched removes the crossing rule as well as the strokes."""
    pdf = tmp_path / "sig_form.pdf"
    _make_pdf_with_signature_rule(pdf)

    cfg = _config_for(tmp_path, pdf)
    # Patch the loaded config dict to request the old REMOVE_IF_TOUCHED behaviour.
    with open(cfg, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    raw["fields"][0]["erase_graphics"] = "touched"
    with open(cfg, "w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f)

    out = tmp_path / "out"
    ret = cli_main(
        ["run", "--config", str(cfg), "--input", str(pdf), "--out", str(out), "--seed", "7"]
    )
    assert ret == 0

    out_doc = pymupdf.open(str(out / "sig_form.masked.pdf"))
    out_page = out_doc[0]
    # The crossing rule should be gone because the full-box redaction touched it.
    rule_spanners = [
        d for d in out_page.get_drawings()
        if d.get("rect") and d["rect"][0] <= 55 and d["rect"][2] >= 395
    ]
    assert not rule_spanners, "touched mode should remove the crossing rule"
    out_doc.close()

@requires_form_src
def test_region_with_scribble_draws_replacement_signature(tmp_path: Path) -> None:
    """A region field with signature_scribble must erase the ink AND draw a new one."""
    pdf = FORM_SRC
    sig_box = [226, 390, 375, 450]

    cfg = {
        "version": 2,
        "name": "sigdraw",
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 45, "min_anchor_score": 0.7, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "signature",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": sig_box,
                "generator": {"type": "signature_scribble"},
                "erase_graphics": "bands",
                "verify": True,
            }
        ],
    }
    cfg_path = tmp_path / "sigdraw.yaml"
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)

    out = tmp_path / "out"
    ret = cli_main(
        ["run", "--config", str(cfg_path), "--input", str(pdf), "--out", str(out), "--seed", "3"]
    )
    assert ret == 0

    doc = pymupdf.open(str(out / "form_src.masked.pdf"))
    page = doc[0]

    # The original vector signature is gone.
    for d in page.get_drawings():
        r = d.get("rect")
        if r is None:
            continue
        rx0, ry0, rx1, ry1 = r
        assert not (
            rx0 >= sig_box[0] and rx1 <= sig_box[2] and ry0 >= sig_box[1] and ry1 <= sig_box[3]
        ), "original signature drawing survived"

    # A replacement image landed inside the box.
    placed = []
    for img in page.get_images():
        placed.extend(page.get_image_rects(img[0]))
    assert placed, "no replacement signature image inserted"
    inside = [
        r
        for r in placed
        if r.x0 >= sig_box[0] - 2 and r.x1 <= sig_box[2] + 2
        and r.y0 >= sig_box[1] - 2 and r.y1 <= sig_box[3] + 2
    ]
    assert inside, f"replacement image not inside the field box: {placed}"

    # Something is actually drawn there (ink well above the bare rule).
    assert _ink_fraction(page, sig_box, dpi=200) > 0.015

    # Text layer is intact.
    assert len(page.get_text()) > 100

    # Manifest records the new status.
    import json

    rec = json.loads((out / "manifest.jsonl").read_text().strip().splitlines()[0])
    assert rec["fields"][0]["status"] == "replaced-signature"
    doc.close()


def test_region_patch_preserves_colored_paper(tmp_path: Path) -> None:
    """A colored scan must not become a white rectangle inside the region."""
    paper = (225, 214, 186)
    image = Image.new("RGB", (612, 792), paper)
    draw = ImageDraw.Draw(image)
    draw.line([(170, 320), (270, 350)], fill=(0, 0, 0), width=8)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    pdf = tmp_path / "colored_scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=buffer.getvalue())
    doc.save(str(pdf))
    doc.close()

    cfg = {
        "version": 2,
        "name": "colored_region",
        "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "fields": [
            {
                "name": "signature",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": list(BOX),
                "generator": {"type": "blank"},
                "verify": True,
            }
        ],
    }
    cfg_path = tmp_path / "colored_region.yaml"
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(cfg_path), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )

    out_doc = pymupdf.open(str(out / "colored_scan.masked.pdf"))
    out_page = out_doc[0]
    pix = out_page.get_pixmap(clip=pymupdf.Rect(BOX), dpi=100)
    rendered = np.array(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
    out_doc.close()

    # Sample the box interior away from the inpainted scribble.
    sample = rendered[10:40, 10:40].reshape(-1, 3).mean(axis=0)
    assert np.all(np.abs(sample - np.array(paper)) < 45), (
        f"region patch lost the scan paper color: {sample}"
    )
    assert sample.mean() < 245, "region patch was replaced with white"
