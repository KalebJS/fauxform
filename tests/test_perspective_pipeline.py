"""Perspective configuration flows through the preprocess stage."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pymupdf
import yaml

from fauxform_core import PipelineContext, load_config
from fauxform_pipeline import run_stage

QUAD = [80.0, 60.0, 520.0, 100.0, 560.0, 740.0, 40.0, 700.0]


def _raster_pdf(path: Path) -> None:
    image = np.full((800, 600, 3), 50, np.uint8)
    polygon = np.array([[80, 60], [520, 100], [560, 740], [40, 700]], np.int32)
    cv2.fillConvexPoly(image, polygon, (250, 250, 250))
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    assert ok
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_image(page.rect, stream=encoded.tobytes())
    doc.save(str(path))
    doc.close()


def _config(tmp_path: Path, pdf: Path, preprocess: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "perspective",
                "reference": {"pdf": str(pdf), "dpi": 100, "pages": {"page_1": 1}},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                    **preprocess,
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _run(config_path: Path, pdf: Path, tmp_path: Path):
    config = load_config(config_path)
    context = PipelineContext(
        input_path=pdf,
        out_dir=tmp_path / "out",
        config=config,
        config_dir=tmp_path,
    )
    return run_stage("preprocess", context)


def test_manual_quad_reaches_the_stage_report(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _raster_pdf(pdf)
    config = _config(tmp_path, pdf, {"perspective_quad": QUAD})

    result = _run(config, pdf, tmp_path)

    assert result.ok
    assert result.data["perspective"]["method"] == "manual"
    assert result.data["perspective"]["quad"] == QUAD
    assert result.data["transform"]["perspective_quad"] == QUAD
    assert result.metrics["perspective_method"] == "manual"
    assert result.metrics["perspective_applied"] is True


def test_auto_detection_reaches_the_stage_report(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _raster_pdf(pdf)
    config = _config(tmp_path, pdf, {"perspective": True})

    result = _run(config, pdf, tmp_path)

    assert result.ok
    assert result.data["perspective"]["method"] == "auto"
    assert result.data["perspective"]["quad"] is not None
    assert result.metrics["perspective_applied"] is True


def test_text_page_perspective_is_reported_not_applied(tmp_path: Path) -> None:
    pdf = tmp_path / "text.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 72), "Account summary", fontsize=12)
    doc.save(str(pdf))
    doc.close()
    config = _config(tmp_path, pdf, {"perspective": True})

    result = _run(config, pdf, tmp_path)

    assert result.ok
    assert result.data["perspective"]["method"] == "text-layer"
    assert result.data["transform"]["perspective_quad"] is None
    assert result.metrics["perspective_applied"] is False
    assert any("text-layer" in warning for warning in result.warnings)


def test_run_masks_a_raster_page_with_a_non_identity_perspective_quad(
    tmp_path: Path,
) -> None:
    import json

    from fauxform_cli import main as cli_main

    image = np.full((800, 600, 3), 50, np.uint8)
    cv2.rectangle(image, (60, 60), (540, 740), (250, 250, 250), -1)
    cv2.putText(
        image,
        "ACCOUNT 1234",
        (150, 250),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 0, 0),
        2,
    )
    pdf = tmp_path / "skewed_scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    assert ok
    page.insert_image(page.rect, stream=encoded.tobytes())
    doc.save(str(pdf))
    doc.close()

    quad = [20, 15, 585, 35, 575, 785, 15, 765]
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "skewed-perspective",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                    "perspective_quad": quad,
                },
                "fields": [
                    {
                        "name": "account",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [110, 165, 330, 205],
                        "generator": {"type": "constant", "value": "0000"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["pages"][0]["preprocess"]["perspective_quad"] == [
        float(value) for value in quad
    ]
    field = record["fields"][0]
    assert field["status"].startswith("replaced")
    assert field["box_source"] != field["box_target"]
    masked = pymupdf.open(str(out / "skewed_scan.masked.pdf"))
    try:
        text = masked[0].get_text()
        assert "ACCOUNT 1234" not in text
    finally:
        masked.close()


def test_run_masks_a_raster_page_with_a_perspective_transform(tmp_path: Path) -> None:
    import json

    from fauxform_cli import main as cli_main

    image = np.full((800, 600, 3), 50, np.uint8)
    cv2.rectangle(image, (60, 60), (540, 740), (250, 250, 250), -1)
    cv2.putText(
        image,
        "ACCOUNT 1234",
        (150, 250),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 0, 0),
        2,
    )
    pdf = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    assert ok
    page.insert_image(page.rect, stream=encoded.tobytes())
    doc.save(str(pdf))
    doc.close()

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "perspective-run",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                    "perspective_quad": [0, 0, 600, 0, 600, 800, 0, 800],
                },
                "fields": [
                    {
                        "name": "account",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [100, 160, 320, 200],
                        "generator": {"type": "constant", "value": "0000"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["pages"][0]["preprocess"]["perspective_quad"] == [
        0.0,
        0.0,
        600.0,
        0.0,
        600.0,
        800.0,
        0.0,
        800.0,
    ]
    assert record["fields"][0]["status"] != "error"
    assert (out / "scan.masked.pdf").exists()
