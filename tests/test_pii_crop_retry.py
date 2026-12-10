"""Scan-on-run PII boxes must follow the final preprocess frame."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from formmask_cli import main as cli_main
from formmask_ocr import MissingDependency, get_engine


def _has_tesseract() -> bool:
    try:
        get_engine("tesseract")
    except MissingDependency:
        return False
    return True


def _scan_pdf(path: Path) -> None:
    text = pymupdf.open()
    page = text.new_page(width=612, height=792)
    # A large visible frame keeps the content crop above the minimum coverage
    # and excludes the blank top-left margin where the configured field sits.
    page.draw_rect(pymupdf.Rect(100, 100, 500, 700), color=(0, 0, 0), width=2)
    page.insert_text((300, 500), "ACCOUNT 1234 5678 9012", fontsize=18)
    source = text[0].get_pixmap(dpi=150)
    text.close()

    doc = pymupdf.open()
    try:
        scan = doc.new_page(width=612, height=792)
        scan.insert_image(scan.rect, pixmap=source)
        doc.save(str(path))
    finally:
        doc.close()


@pytest.mark.skipif(not _has_tesseract(), reason="tesseract is not installed")
def test_scan_on_run_reobserves_after_a_crop_retry(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _scan_pdf(pdf)

    config = tmp_path / "scan.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "crop_retry",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {
                    "ocr": "always",
                    "ocr_engine": "tesseract",
                    "ocr_language": "eng",
                },
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "content",
                    "deskew": "off",
                },
                "pii": {"scan_on_run": True, "detector": "regex"},
                "fields": [
                    {
                        "name": "margin",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "blank",
                        "box": [20, 20, 120, 60],
                        "generator": {"type": "blank"},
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
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 0
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert any("content crop would exclude" in warning for warning in record["warnings"])
    account = next(
        candidate
        for candidate in record["pii_candidates"]
        if candidate["pii_type"] == "account"
    )
    # The visible account number is near (300, 500) in page coordinates.  If
    # the OCR box stayed in the old cropped frame, unmapping it with the
    # uncropped transform would leave it near the top-left corner.
    assert account["box_source"][0] > 250, account
    assert account["box_source"][1] > 450, account
    assert account["box_ref"][0] > 250, account
    assert account["box_ref"][1] > 450, account
