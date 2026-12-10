"""Deskew pre-pass: pages that arrive rotated are straightened before masking."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import pymupdf
import pytest
import yaml

from formmask_cli import main as cli_main
from formmask_core import page_to_numpy
from formmask_registration import register_reference_to_target

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tmpcheck/form_scan.pdf"
DPI = 150

pytestmark = pytest.mark.skipif(
    not SRC.exists(),
    reason="requires gitignored tmpcheck/form_scan.pdf",
)


def _rotated_scan(tmp_path: Path, angle_deg: float) -> tuple[Path, float]:
    """Return an image-only PDF whose page is rotated by ``angle_deg``."""
    page = pymupdf.open(str(SRC))[0]
    img = page_to_numpy(page, dpi=DPI)
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle_deg, 1.0)
    warped = cv2.warpAffine(
        img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )
    png = tmp_path / f"rot{angle_deg}.png"
    cv2.imwrite(str(png), cv2.cvtColor(warped, cv2.COLOR_RGB2BGR))

    out = tmp_path / f"rot{angle_deg}.pdf"
    doc = pymupdf.open()
    p = doc.new_page(width=page.rect.width, height=page.rect.height)
    p.insert_image(p.rect, filename=str(png))
    doc.save(str(out))
    doc.close()
    return out, angle_deg


def _config(tmp_path: Path, pdf: Path, deskew: str) -> Path:
    cfg = {
        "version": 2,
        "name": f"deskew-{deskew}",
        "reference": {"pdf": str(SRC), "dpi": DPI, "pages": {"page_1": 1}},
        "preprocess": {"crop": "off"},
        "defaults": {"search_radius": 45, "min_anchor_score": 0.7, "deskew": deskew},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "page_1",
                "page": 1,
                "kind": "text",
                "box": [218, 186, 420, 204],
                "generator": {"type": "person_name"},
            }
        ],
    }
    path = tmp_path / f"cfg-{deskew}.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


def _output_angle(pdf: Path) -> float:
    """How rotated is this page relative to the reference? 0 means upright."""
    ref = pymupdf.open(str(SRC))[0]
    tgt = pymupdf.open(str(pdf))[0]
    reg = register_reference_to_target(ref, tgt, DPI)
    return reg.angle_deg


def _run(tmp_path: Path, deskew: str, rotated: Path) -> tuple[dict, Path]:
    cfg = _config(tmp_path, rotated, deskew)
    out = tmp_path / f"out-{deskew}"
    rc = cli_main(
        ["run", "--config", str(cfg), "--input", str(rotated), "--out", str(out), "--seed", "1"]
    )
    assert rc == 0
    rec = json.loads((out / "manifest.jsonl").read_text().strip().splitlines()[0])
    masked = out / f"{rotated.stem}.masked.pdf"
    assert masked.exists()
    return rec, masked


def test_rotated_scan_is_measured_and_straightened(tmp_path: Path) -> None:
    rotated, angle = _rotated_scan(tmp_path, 3.0)

    # The input really is rotated.
    assert abs(_output_angle(rotated)) > 2.0

    rec, masked = _run(tmp_path, "straighten", rotated)

    assert rec["deskew"] and rec["deskew"][0]["mode"] == "straighten"
    assert abs(abs(rec["deskew"][0]["angle_deg"]) - 3.0) < 0.5

    # Output page is upright: registering it against the reference finds ~0 deg.
    assert abs(_output_angle(masked)) < 0.4

    # And the field was actually rewritten there.
    assert rec["fields"][0]["status"].startswith("replaced")
    assert rec["verify"]["old_removed"] is True


def test_rotate_back_preserves_original_tilt(tmp_path: Path) -> None:
    rotated, _ = _rotated_scan(tmp_path, 3.0)
    rec, masked = _run(tmp_path, "rotate-back", rotated)

    assert rec["deskew"][0]["mode"] == "rotate-back"
    # Tilt is restored, so the output still matches the skewed input.
    assert abs(abs(_output_angle(masked)) - 3.0) < 0.6


def test_rotate_back_keeps_link_hotspots(tmp_path: Path) -> None:
    rotated, _ = _rotated_scan(tmp_path, 3.0)
    linked = tmp_path / "linked.pdf"
    doc = pymupdf.open(str(rotated))
    try:
        doc[0].insert_link(
            {
                "kind": pymupdf.LINK_URI,
                "from": pymupdf.Rect(100, 100, 200, 140),
                "uri": "https://example.invalid",
            }
        )
        doc.save(str(linked))
    finally:
        doc.close()

    _, masked = _run(tmp_path, "rotate-back", linked)

    in_doc = pymupdf.open(str(linked))
    out_doc = pymupdf.open(str(masked))
    try:
        input_link = pymupdf.Rect(in_doc[0].get_links()[0]["from"])
        output_link = pymupdf.Rect(out_doc[0].get_links()[0]["from"])
    finally:
        in_doc.close()
        out_doc.close()

    input_center = ((input_link.x0 + input_link.x1) / 2, (input_link.y0 + input_link.y1) / 2)
    output_center = (
        (output_link.x0 + output_link.x1) / 2,
        (output_link.y0 + output_link.y1) / 2,
    )
    # The rotate-back frame is the pre-deskew frame, so the link must return
    # to its original rectangle (within rounding), not stay deskewed.
    assert abs(output_center[0] - input_center[0]) < 1.0
    assert abs(output_center[1] - input_center[1]) < 1.0
    assert abs(output_link.x0 - input_link.x0) < 1.5
    assert abs(output_link.y0 - input_link.y0) < 1.5
    assert abs(output_link.x1 - input_link.x1) < 1.5
    assert abs(output_link.y1 - input_link.y1) < 1.5


def test_deskew_off_is_exact_legacy_behaviour(tmp_path: Path) -> None:
    rotated, _ = _rotated_scan(tmp_path, 3.0)
    rec, masked = _run(tmp_path, "off", rotated)

    assert rec["deskew"][0]["mode"] == "off"
    assert abs(abs(_output_angle(masked)) - 3.0) < 0.6


def test_upright_page_is_left_alone(tmp_path: Path) -> None:
    """A page already straight must not be resampled."""
    unrotated, _ = _rotated_scan(tmp_path, 0.0)
    rec, _ = _run(tmp_path, "straighten", unrotated)
    assert rec["deskew"][0]["mode"] == "off"
