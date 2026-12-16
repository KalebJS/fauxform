"""Regression: scanned I-9 values are fully erased and replacements fit."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

from fauxform_cli import main as cli_main
from fauxform_core import load_config, page_to_numpy
from fauxform_masking.raster_layer import (
    _pil_font,
    _raster_inpaint_and_draw,
)
from fauxform_masking.verify import _residual_old_ink_fraction
from fauxform_pipeline.observe import normalized_target_image, observe_page

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "examples" / "real_forms" / "i9_scan.yaml"
DPI = 300


def _manifest(out: Path) -> dict:
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


def _field(record: dict, name: str) -> dict:
    for row in record["fields"]:
        if row["name"] == name:
            return row
    raise AssertionError(f"missing field {name}")


def test_i9_scan_erases_old_values_and_fits_replacements(
    samples: Path,
    tmp_path: Path,
) -> None:
    input_pdf = samples / "generated" / "i9_scan.pdf"
    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(CONFIG),
                "--input",
                str(input_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert record["verify"]["ok"] is True
    assert record["verify"]["fields_failed"] == 0

    in_doc = pymupdf.open(str(input_pdf))
    out_doc = pymupdf.open(str(out / "i9_scan.masked.pdf"))
    try:
        # crop: off must keep the scan's page size.
        assert out_doc[0].rect == in_doc[0].rect

        config = load_config(CONFIG)
        observed = observe_page(config, in_doc[0], 1)
        in_img = normalized_target_image(in_doc[0], observed.preprocess, DPI)
        out_img = page_to_numpy(out_doc[0], DPI)
    finally:
        in_doc.close()
        out_doc.close()
    assert in_img.shape == out_img.shape

    text_fields = [
        row
        for row in record["fields"]
        if row.get("kind") == "text" and row.get("new_text")
    ]
    assert text_fields
    for row in text_fields:
        residual = _residual_old_ink_fraction(
            in_img,
            out_img,
            row["box_target"],
            DPI,
            str(row["new_text"]),
            row.get("font_size_pt"),
            row.get("baseline_pt"),
            row.get("draw_x_pt"),
        )
        assert residual is None or residual < 0.35, (
            f"{row['name']}: old ink still visible (residual={residual})"
        )

    # The reference values are 10 pt Helvetica.  Replacements should stay near
    # that size instead of the 16.5 pt labels-as-glyphs overestimate.
    for name in (
        "employee_last_name",
        "employee_email",
        "employee_phone",
        "employer_representative",
        "employer_organization",
    ):
        row = _field(record, name)
        size = float(row["font_size_pt"])
        assert 8.5 <= size <= 11.0, f"{name}: unexpected font size {size}"

    # A long email must not run into the phone cell.
    email = _field(record, "employee_email")
    phone = _field(record, "employee_phone")
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    font = _pil_font(int(round(float(email["font_size_pt"]) * DPI / 72.0)))
    width_pt = draw.textlength(str(email["new_text"]), font=font) * 72.0 / DPI
    assert float(email["box_target"][0]) + width_pt <= float(phone["box_target"][0]) + 1.0


def _px_box_to_pt(box: tuple[int, int, int, int]) -> list[float]:
    return [value * 72.0 / DPI for value in box]


def _dense_text_image() -> tuple[np.ndarray, list[float]]:
    dpi = DPI
    image = Image.new("RGB", (500, 220), "white")
    draw = ImageDraw.Draw(image)
    # A cell border running through the field must survive.
    draw.rectangle([60, 10, 62, 210], fill=(0, 0, 0))
    font = _pil_font(int(round(12 * dpi / 72.0)))
    draw.text((90, 170), "MMMMMMMMMMMMMM", fill=(0, 0, 0), font=font, anchor="ls")
    draw.text((300, 170), "WWWWWWWWWW", fill=(0, 0, 0), font=font, anchor="ls")
    return np.array(image), _px_box_to_pt((40, 20, 460, 190))


def test_raster_erase_removes_dense_text_but_keeps_rule() -> None:
    image, box = _dense_text_image()
    patched = _raster_inpaint_and_draw(image, box, "", dpi=DPI)

    gray = np.dot(patched[..., :3], [0.299, 0.587, 0.114]).astype(np.uint8)
    rule = gray[20:190, 60:62]
    assert float(rule.mean()) < 120, "vertical rule was erased"

    # Text rows, away from the rule and box edges.
    text_zone = gray[120:175, 90:440]
    ink = np.abs(text_zone.astype(np.int16) - 255) > 45
    assert float(ink.mean()) < 0.02, "dense text survived the inpaint"

    style: dict[str, float] = {}
    _raster_inpaint_and_draw(
        image,
        _px_box_to_pt((40, 20, 160, 190)),
        "A long replacement value that does not fit",
        dpi=DPI,
        font_size_pt=12.0,
        style_out=style,
    )
    assert style["font_size_pt"] < 12.0
    assert style["font_size_pt"] >= 6.0


def test_measure_ignores_label_sliver_above_value() -> None:
    dpi = DPI
    image = Image.new("L", (420, 160), 255)
    draw = ImageDraw.Draw(image)
    label_font = _pil_font(int(round(7 * dpi / 72.0)))
    value_font = _pil_font(int(round(10 * dpi / 72.0)))
    draw.text((20, 50), "Employee's Email Address", fill=0, font=label_font, anchor="ls")
    draw.text((20, 120), "value@example.com", fill=0, font=value_font, anchor="ls")
    gray = np.array(image)

    from fauxform_masking.raster_layer import _measure_ink_height

    measured = _measure_ink_height(
        gray,
        [0, 55, 420, 150],
        paper=255,
        dpi=dpi,
    )
    expected = 10 * dpi / 72.0 * 0.72
    assert abs(measured - expected) <= 4.0, (measured, expected)

    # A box that starts right at the label's descender must not merge them.
    measured_tight = _measure_ink_height(
        gray,
        [0, 52, 420, 150],
        paper=255,
        dpi=dpi,
    )
    assert measured_tight <= expected + 6.0
