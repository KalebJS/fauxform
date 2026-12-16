"""Quarter-turn page orientation detection."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np
import pymupdf

from fauxform_core.render import page_has_text_layer, page_to_numpy

_OSD_CONFIDENCE_MIN = 1.0
_TEXT_CONFIDENCE_MIN = 0.6


@dataclass(frozen=True)
class OrientationResult:
    """Clockwise quarter-turn needed to make the displayed page upright."""

    rotation_deg: int = 0
    confidence: float = 0.0
    method: str = "none"
    warning: str | None = None


def _snap_quarter(angle_deg: float) -> int:
    """Snap a clockwise angle in degrees to 0/90/180/270."""
    return int(round(angle_deg / 90.0) * 90) % 360


def _rotate_direction_cw(dx: float, dy: float, rotation_deg: int) -> tuple[float, float]:
    """Rotate a direction vector by clockwise quarter-turns."""
    for _ in range((int(rotation_deg) % 360) // 90):
        dx, dy = -dy, dx
    return dx, dy


def _correction_for_direction(dx: float, dy: float) -> int:
    """Return the clockwise quarter-turn that maps a direction to (1, 0)."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 0
    clockwise = math.degrees(math.atan2(dy, dx))
    return _snap_quarter(-clockwise % 360.0)


def _text_direction_orientation(page: pymupdf.Page) -> OrientationResult:
    """Vote on orientation from native text line directions."""
    votes = {0: 0.0, 90: 0.0, 180: 0.0, 270: 0.0}
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span.get("text", "") for span in line.get("spans", []))
            weight = max(1, len(text.strip()))
            dx, dy = line.get("dir", (1.0, 0.0))
            displayed = _rotate_direction_cw(float(dx), float(dy), page.rotation)
            votes[_correction_for_direction(*displayed)] += weight

    total = sum(votes.values())
    if total <= 0:
        return OrientationResult(method="none")

    rotation, weight = max(votes.items(), key=lambda item: item[1])
    confidence = weight / total
    if confidence < _TEXT_CONFIDENCE_MIN:
        return OrientationResult(
            method="text-ambiguous",
            confidence=confidence,
            warning=f"text direction is ambiguous ({confidence:.2f}); leaving orientation unchanged",
        )
    return OrientationResult(
        rotation_deg=rotation,
        confidence=confidence,
        method="text-direction",
    )


def _parse_osd(output: str) -> tuple[int, float] | None:
    rotate_match = re.search(r"^\s*Rotate:\s*(\d+)", output, re.MULTILINE)
    if rotate_match is None:
        return None
    confidence_match = re.search(
        r"^\s*Orientation confidence:\s*([0-9.]+)", output, re.MULTILINE
    )
    confidence = float(confidence_match.group(1)) if confidence_match else 0.0
    return int(rotate_match.group(1)) % 360, confidence


def _tesseract_osd(page: pymupdf.Page, dpi: int = 200) -> OrientationResult:
    """Run Tesseract OSD when the optional dependency is installed."""
    try:
        import pytesseract
        from PIL import Image
    except Exception:
        return OrientationResult(method="osd-unavailable")

    try:
        image = page_to_numpy(page, dpi=dpi)
        gray = np.asarray(Image.fromarray(image).convert("L"))
        output = pytesseract.image_to_osd(Image.fromarray(gray))
        parsed = _parse_osd(output)
    except Exception:  # pragma: no cover - depends on local Tesseract
        return OrientationResult(method="osd-failed")

    if parsed is None:
        return OrientationResult(method="osd-failed")
    rotation, confidence = parsed
    if confidence < _OSD_CONFIDENCE_MIN or rotation % 90:
        return OrientationResult(
            method="osd-low-confidence",
            confidence=confidence,
        )
    return OrientationResult(
        rotation_deg=rotation,
        confidence=confidence,
        method="tesseract-osd",
    )


def analyze_orientation(page: pymupdf.Page, dpi: int = 200) -> OrientationResult:
    """Return the clockwise correction and how it was detected."""
    if page_has_text_layer(page):
        return _text_direction_orientation(page)
    return _tesseract_osd(page, dpi=dpi)


def detect_orientation(page: pymupdf.Page) -> int:
    """Return the clockwise quarter-turn needed to make text upright.

    The value is one of 0/90/180/270 and feeds ``PageTransform.rotation_deg``.
    Native text uses writing direction; image-only pages use Tesseract OSD when
    the optional ``tesseract`` extra is installed.
    """
    return analyze_orientation(page).rotation_deg
