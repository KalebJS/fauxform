"""Regression coverage for duplicate text, region text redaction and rotation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pymupdf
import yaml
from PIL import Image, ImageDraw

from fauxform_cli import main as cli_main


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


def test_duplicate_value_outside_field_keeps_text_path(tmp_path: Path) -> None:
    pdf = tmp_path / "duplicate.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), "Kaleb Smith", fontsize=10)
    page.insert_text((300, 100), "Kaleb Smith", fontsize=10)
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "duplicate.yaml",
        pdf,
        [
            {
                "name": "holder",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [295, 85, 380, 110],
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
    row = record["fields"][0]
    assert row["status"] == "replaced"
    assert record["pages"][0]["status"] == "masked"
    assert record["verify"]["ok"] is True

    out_doc = pymupdf.open(str(out / "duplicate.masked.pdf"))
    try:
        out_page = out_doc[0]
        # The earlier duplicate is outside the field and must survive.
        assert "Kaleb Smith" in out_page.get_text()
        field_text = out_page.get_textbox(pymupdf.Rect(row["box_target"])).strip()
        assert "Kaleb Smith" not in field_text
        assert row["new_text"] in field_text
    finally:
        out_doc.close()


def test_region_erase_graphics_none_keeps_objects_but_masks_visually(
    tmp_path: Path,
) -> None:
    """``none`` preserves vector objects; it does not keep them visible."""
    pdf = tmp_path / "region_none.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((100, 100), "SECRET VALUE", fontsize=12)
    page.insert_text((100, 300), "KEEP ME", fontsize=12)
    # A vector mark inside the field must survive erase_graphics: none.
    page.draw_rect(pymupdf.Rect(110, 88, 160, 108), color=(0, 0, 0), width=1)
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "region_none.yaml",
        pdf,
        [
            {
                "name": "signature",
                "page_type": "page_1",
                "page": 1,
                "kind": "region",
                "box": [90, 85, 250, 120],
                "generator": {"type": "blank"},
                "erase_graphics": "none",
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

    out_doc = pymupdf.open(str(out / "region_none.masked.pdf"))
    try:
        out_page = out_doc[0]
        text = out_page.get_text()
        assert "SECRET VALUE" not in text
        assert "KEEP ME" in text

        box = pymupdf.Rect(90, 85, 250, 120)
        # The vector mark survives in the content stream because graphics
        # redaction is disabled.
        assert any(
            drawing.get("rect") is not None and box.contains(drawing["rect"])
            for drawing in out_page.get_drawings()
        )

        # The local inpainted patch still replaces the field visually, so the
        # old mark and text are not visible even though the object remains.
        pix = out_page.get_pixmap(dpi=200, clip=box)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
        gray = image.mean(axis=2)
        paper = float(np.median(gray))
        ink = (paper - gray) > 45
        assert float(ink.mean()) < 0.01
    finally:
        out_doc.close()


def test_rotated_span_is_replaced_with_original_direction(tmp_path: Path) -> None:
    pdf = tmp_path / "rotated_text.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((200, 200), "OLDNAME", fontsize=20, rotate=90)
    doc.save(str(pdf))
    doc.close()

    doc = pymupdf.open(str(pdf))
    try:
        block = doc[0].get_text("dict")["blocks"][0]
        span = block["lines"][0]["spans"][0]
        box = [
            span["bbox"][0] - 5,
            span["bbox"][1] - 5,
            span["bbox"][2] + 5,
            span["bbox"][3] + 5,
        ]
    finally:
        doc.close()

    config = _write_config(
        tmp_path / "rotated_text.yaml",
        pdf,
        [
            {
                "name": "holder",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": box,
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
    row = record["fields"][0]
    assert row["status"] == "replaced"
    assert record["verify"]["ok"] is True

    out_doc = pymupdf.open(str(out / "rotated_text.masked.pdf"))
    try:
        out_page = out_doc[0]
        assert "OLDNAME" not in out_page.get_text()
        lines = [
            line
            for block in out_page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            if row["new_text"]
            in "".join(span.get("text", "") for span in line.get("spans", []))
        ]
        assert lines
        dx, dy = lines[0]["dir"]
        assert abs(dx) <= 0.05
        assert dy <= -0.95
    finally:
        out_doc.close()


def test_overlay_image_on_rotated_text_page_stays_upright(tmp_path: Path) -> None:
    pdf = tmp_path / "rotated_overlay.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((20, 20), "KEEP", fontsize=10)
    page.set_rotation(90)
    doc.save(str(pdf))
    doc.close()

    source = Image.new("RGB", (120, 40), (255, 255, 255))
    draw = ImageDraw.Draw(source)
    draw.rectangle((0, 0, 59, 39), fill=(255, 0, 0))
    draw.rectangle((60, 0, 119, 39), fill=(0, 0, 255))
    image_path = tmp_path / "overlay.png"
    source.save(image_path)

    config = _write_config(
        tmp_path / "rotated_overlay.yaml",
        pdf,
        [
            {
                "name": "mark",
                "page_type": "page_1",
                "page": 1,
                "kind": "overlay_image",
                "box": [50, 100, 200, 150],
                "generator": {
                    "type": "constant",
                    "value": "",
                    "image": str(image_path),
                },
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
    box = pymupdf.Rect(record["fields"][0]["box_target"])
    out_doc = pymupdf.open(str(out / "rotated_overlay.masked.pdf"))
    try:
        out_page = out_doc[0]
        pix = out_page.get_pixmap(dpi=150, clip=box)
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
    finally:
        out_doc.close()

    red = image[:, :, 0].astype(int) > 150
    blue = image[:, :, 2].astype(int) > 150
    red_x = np.where(red)[1]
    blue_x = np.where(blue)[1]
    assert red_x.size and blue_x.size
    assert red_x.mean() < blue_x.mean()


def test_overlay_image_path_resolves_against_config_directory(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "overlay_relative.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((20, 20), "KEEP", fontsize=10)
    doc.save(str(pdf))
    doc.close()

    config_dir = tmp_path / "config"
    assets = config_dir / "assets"
    assets.mkdir(parents=True)
    source = Image.new("RGB", (60, 30), (255, 0, 0))
    source.save(assets / "overlay.png")

    config = _write_config(
        config_dir / "overlay_relative.yaml",
        pdf,
        [
            {
                "name": "mark",
                "page_type": "page_1",
                "page": 1,
                "kind": "overlay_image",
                "box": [50, 100, 200, 150],
                "generator": {
                    "type": "constant",
                    "value": "",
                    "image": "assets/overlay.png",
                },
                "verify": True,
            }
        ],
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )
    record = _manifest(out)
    assert record["fields"][0]["status"] == "overlay"


def test_missing_overlay_image_fails_run(tmp_path: Path) -> None:
    pdf = tmp_path / "missing_overlay.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((20, 20), "KEEP", fontsize=10)
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "missing_overlay.yaml",
        pdf,
        [
            {
                "name": "mark",
                "page_type": "page_1",
                "page": 1,
                "kind": "overlay_image",
                "box": [50, 100, 200, 150],
                "generator": {
                    "type": "constant",
                    "value": "",
                    "image": "assets/does-not-exist.png",
                },
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 1
    )
    record = _manifest(out)
    row = record["fields"][0]
    assert row["status"] == "overlay-missing-verify-failed"
    assert any("overlay image is missing" in error for error in row["verify_errors"])
    assert any("overlay image is missing" in warning for warning in record["warnings"])


def test_corrupt_input_exits_nonzero(tmp_path: Path) -> None:
    reference = tmp_path / "reference.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((50, 80), "Name:", fontsize=10)
    page.insert_text((120, 80), "Old Value", fontsize=10)
    doc.save(str(reference))
    doc.close()

    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"not a pdf")

    config = _write_config(
        tmp_path / "corrupt.yaml",
        reference,
        [
            {
                "name": "name",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [115, 70, 220, 90],
                "generator": {"type": "person_name"},
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(bad), "--out", str(out), "--seed", "1"]
        )
        == 1
    )

    record = _manifest(out)
    assert record["status"] == "error"


def test_signature_image_uses_the_document_seed() -> None:
    from types import SimpleNamespace

    from fauxform_generators import ValueCache, seed_for
    from fauxform_masking.raster_layer import _signature_png

    field = SimpleNamespace(
        name="signature",
        generator={"type": "signature_scribble"},
    )
    box = [0, 0, 200, 100]
    first = _signature_png(
        field,
        ValueCache(seed_for("cfg", "a.pdf", 1)),
        box,
        dpi=150,
    )
    same = _signature_png(
        field,
        ValueCache(seed_for("cfg", "a.pdf", 1)),
        box,
        dpi=150,
    )
    other = _signature_png(
        field,
        ValueCache(seed_for("cfg", "b.pdf", 1)),
        box,
        dpi=150,
    )

    assert first == same
    assert first != other


def test_signature_image_shares_by_entity_key() -> None:
    from types import SimpleNamespace

    from fauxform_generators import ValueCache, seed_for
    from fauxform_masking.raster_layer import _signature_png

    cache = ValueCache(seed_for("cfg", "a.pdf", 1))
    box = [0, 0, 200, 100]
    employee = SimpleNamespace(
        name="employee_signature",
        generator={"type": "signature_scribble", "key": "employee"},
    )
    rehire = SimpleNamespace(
        name="rehire_signature",
        generator={"type": "signature_scribble", "key": "employee"},
    )
    employer = SimpleNamespace(
        name="employer_signature",
        generator={"type": "signature_scribble", "key": "employer_rep"},
    )

    first = _signature_png(employee, cache, box, dpi=150)
    same = _signature_png(rehire, cache, box, dpi=150)
    other = _signature_png(employer, cache, box, dpi=150)

    assert first == same
    assert first != other


def test_missing_overlay_fails_on_an_image_only_page(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((20, 20), "KEEP", fontsize=10)
    pix = page.get_pixmap(dpi=150)
    doc.close()

    pdf = tmp_path / "raster_overlay.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(page.rect, pixmap=pix)
    doc.save(str(pdf))
    doc.close()

    config = _write_config(
        tmp_path / "raster_missing_overlay.yaml",
        pdf,
        [
            {
                "name": "mark",
                "page_type": "page_1",
                "page": 1,
                "kind": "overlay_image",
                "box": [50, 100, 200, 150],
                "generator": {
                    "type": "constant",
                    "value": "",
                    "image": "assets/does-not-exist.png",
                },
                "verify": True,
            }
        ],
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 1
    )

    record = _manifest(out)
    row = record["fields"][0]
    assert row["image_backed"] is True
    assert row["status"] == "overlay-missing-verify-failed"
    assert any("overlay image is missing" in error for error in row["verify_errors"])
