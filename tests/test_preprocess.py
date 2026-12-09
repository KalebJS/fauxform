"""Preprocessing end-to-end: crop, deskew, orientation and preview mapping."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest
import yaml
from PIL import Image

from formmask_cli import main as cli_main
from formmask_core.render import page_to_numpy
from formmask_core.schemas import PageTransform
from formmask_masking.engine import _apply_transform_to_image as masking_transform
from formmask_preprocess import apply_transform_to_image


def _write_config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _manifest(out: Path) -> dict:
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


def _raster_pdf(source_pdf: Path, target: Path, rotate_deg: float = 0.0) -> None:
    doc = pymupdf.open(str(source_pdf))
    try:
        page = doc[0]
        image = page_to_numpy(page, dpi=200)
        width, height = page.rect.width, page.rect.height
    finally:
        doc.close()
    if rotate_deg:
        h, w = image.shape[:2]
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), rotate_deg, 1.0)
        image = cv2.warpAffine(
            image,
            matrix,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255),
        )
    out = pymupdf.open()
    page = out.new_page(width=width, height=height)
    bio = io.BytesIO()
    Image.fromarray(image).save(bio, format="PNG")
    page.insert_image(page.rect, stream=bio.getvalue())
    out.save(str(target))
    out.close()


def _page_config(reference: Path, field_box: list[float], kind: str = "text") -> dict:
    return {
        "version": 1,
        "name": "preprocess-test",
        "reference": {"pdf": str(reference), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
        "fields": [
            {
                "name": "holder_name",
                "page": 1,
                "kind": kind,
                "box": field_box,
                "generator": {"type": "constant", "value": "Masked Value"}
                if kind == "text"
                else {"type": "blank"},
            }
        ],
    }


def test_text_page_crop_maps_boxes_both_ways(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    config_path = _write_config(
        tmp_path,
        _page_config(multipage_pdf, [230, 177, 300, 195]),
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config_path), "--input", str(multipage_pdf), "--out", str(out), "--seed", "4"]
        )
        == 0
    )
    record = _manifest(out)
    page = record["pages"][0]
    transform = page["preprocess"]
    assert transform["crop_box"] is not None
    assert transform["normalized_width"] < transform["source_width"]
    assert page["registration"]["method"] == "similarity"

    field = page["fields"][0]
    assert field["status"] == "replaced"
    assert field["box_source"] != field["box_target"]
    assert field["box_source"][0] > field["box_target"][0]

    out_doc = pymupdf.open(str(out / f"{multipage_pdf.stem}.masked.pdf"))
    try:
        out_page = out_doc[0]
        assert out_page.rect.width < 612
        assert "Masked Value" in out_page.get_text()
        assert "Kaleb Smith" not in out_page.get_text()
    finally:
        out_doc.close()
    assert record["verify"]["old_removed"] is True


def test_raster_page_crop_and_deskew(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    scan = tmp_path / "statement_scan.pdf"
    _raster_pdf(multipage_pdf, scan, rotate_deg=1.5)
    config_path = _write_config(
        tmp_path,
        _page_config(multipage_pdf, [230, 177, 300, 195], kind="blank"),
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            ["run", "--config", str(config_path), "--input", str(scan), "--out", str(out), "--seed", "5"]
        )
        == 0
    )
    record = _manifest(out)
    page = record["pages"][0]
    assert page["preprocess"]["crop_box"] is not None
    assert abs(page["preprocess"]["deskew_deg"]) > 1.0
    assert page["deskew"]["mode"] == "straighten"
    assert abs(abs(page["deskew"]["angle_deg"]) - 1.5) < 0.5
    assert record["verify"]["old_removed"] is True
    assert record["verify"]["changed_outside_fields"] < 0.02

    out_doc = pymupdf.open(str(out / f"{scan.stem}.masked.pdf"))
    try:
        assert out_doc[0].rect.width < 612
        assert out_doc[0].get_text().strip() == ""
    finally:
        out_doc.close()


def test_image_orientation_is_corrected_when_osd_is_available(
    tmp_path: Path,
    scan_pdf: Path,
) -> None:
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract binary not installed")
    try:
        import pytesseract  # noqa: F401
    except Exception:
        pytest.skip("pytesseract not installed")

    # Rotate the scan content a quarter turn clockwise.
    doc = pymupdf.open(str(scan_pdf))
    try:
        image = page_to_numpy(doc[0], dpi=200)
        width, height = doc[0].rect.width, doc[0].rect.height
    finally:
        doc.close()
    rotated = np.rot90(image, k=3)
    rotated_pdf = tmp_path / "rotated_scan.pdf"
    out = pymupdf.open()
    page = out.new_page(width=width, height=height)
    bio = io.BytesIO()
    Image.fromarray(rotated).save(bio, format="PNG")
    page.insert_image(page.rect, stream=bio.getvalue())
    out.save(str(rotated_pdf))
    out.close()

    config_path = _write_config(
        tmp_path,
        _page_config(scan_pdf, [210, 105, 290, 119], kind="blank"),
    )
    result_dir = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(rotated_pdf),
                "--out",
                str(result_dir),
                "--seed",
                "6",
            ]
        )
        == 0
    )
    record = _manifest(result_dir)
    page_record = record["pages"][0]
    rotation = page_record["preprocess"]["rotation_deg"]
    assert rotation in (90, 270)
    out_doc = pymupdf.open(str(result_dir / "rotated_scan.masked.pdf"))
    try:
        assert out_doc[0].rect.width > out_doc[0].rect.height
    finally:
        out_doc.close()


def test_crop_that_would_exclude_a_field_is_disabled(tmp_path: Path) -> None:
    pdf = tmp_path / "sparse_form.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 72), "Form header", fontsize=14)
    for row in range(8):
        page.insert_text((72, 120 + row * 24), "Content line " + ("X" * 50), fontsize=11)
    page.draw_line((72, 78), (540, 78), width=1)
    doc.save(str(pdf))
    doc.close()

    config_path = _write_config(
        tmp_path,
        _page_config(pdf, [500, 650, 560, 680], kind="blank"),
    )
    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config_path), "--input", str(pdf), "--out", str(out), "--seed", "8"]
        )
        == 0
    )
    record = _manifest(out)
    page_record = record["pages"][0]
    assert page_record["preprocess"]["crop_box"] is None
    assert any(
        "content crop would exclude" in warning for warning in page_record["warnings"]
    )
    out_doc = pymupdf.open(str(out / "sparse_form.masked.pdf"))
    try:
        assert out_doc[0].rect.width == 612
        assert out_doc[0].rect.height == 792
    finally:
        out_doc.close()


def test_masking_image_transform_matches_preprocess() -> None:
    rng = np.random.default_rng(7)
    image = rng.integers(0, 256, size=(400, 300, 3), dtype=np.uint8)
    transform = PageTransform(
        rotation_deg=90,
        crop_box=(10, 20, 200, 320),
        deskew_deg=-1.25,
        source_width=300,
        source_height=400,
    )
    expected = apply_transform_to_image(image, transform, dpi=72)
    actual = masking_transform(image, transform, 72)
    np.testing.assert_array_equal(actual, expected)


def test_stage_preprocess_reports_detections(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    config_path = _write_config(
        tmp_path,
        _page_config(multipage_pdf, [230, 177, 300, 195]),
    )
    out = tmp_path / "stage"
    assert (
        cli_main(
            [
                "stage",
                "preprocess",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report = json.loads((out / "preprocess_report.json").read_text(encoding="utf-8"))
    assert report["data"]["crop"]["box"] is not None
    assert report["data"]["normalized_size"][0] < report["data"]["page_size"][0]
    assert report["metrics"]["crop_coverage"] < 1.0
