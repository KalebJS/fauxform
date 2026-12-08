"""Test 11: region redaction on text-layer page keeps crossing lines."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
import yaml
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from formmask.cli import main as cli_main


SIG_BOX = [150, 450, 300, 500]  # x0, y0, x1, y1 in pt
RULE_Y = 475


def _make_pdf_with_signature_rule(path: Path) -> None:
    """Text PDF with a rule crossing a signature box and strokes inside it."""
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter

    c.setFont("Helvetica", 10)
    c.drawString(72, height - 120, "Signature:")

    # Rule crosses the entire field (extends past both sides of the box).
    c.line(50, RULE_Y, 400, RULE_Y)

    # Signature strokes drawn fully inside the box.
    p = c.beginPath()
    p.moveTo(SIG_BOX[0] + 10, RULE_Y - 10)
    p.lineTo(SIG_BOX[0] + 40, RULE_Y + 15)
    p.lineTo(SIG_BOX[0] + 80, RULE_Y - 5)
    p.lineTo(SIG_BOX[0] + 120, RULE_Y + 10)
    c.drawPath(p)
    c.save()


def _config_for(tmp_path: Path, pdf: Path) -> Path:
    cfg = {
        "version": 1,
        "name": "region_redaction",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "signature",
                "page": 1,
                "kind": "region",
                "box": list(SIG_BOX),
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
    # The crossing rule survives because it is not fully covered by the box.
    assert len(drawings) >= 1

    # No drawing should be fully contained inside the redaction box.
    for d in drawings:
        rect = d.get("rect")
        if rect is None:
            continue
        rx0, ry0, rx1, ry1 = rect
        if rx0 >= SIG_BOX[0] and rx1 <= SIG_BOX[2] and ry0 >= SIG_BOX[1] and ry1 <= SIG_BOX[3]:
            raise AssertionError("signature strokes inside the box were not removed")

    # At least one drawing spans the rule's full horizontal extent.
    rule_spanners = [
        d for d in drawings
        if d.get("rect") and d["rect"][0] <= 55 and d["rect"][2] >= 395
    ]
    assert rule_spanners, "crossing rule vector path was removed"

    out_doc.close()
