"""Residual skew estimation."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

_MAX_DIMENSION = 800
_MAX_ANGLE = 10.0


@dataclass(frozen=True)
class DeskewEstimate:
    """Detected corrective skew and the search's confidence."""

    angle_deg: float = 0.0
    confidence: float = 0.0
    method: str = "projection"


def _projection_score(ink: np.ndarray, angle_deg: float) -> float:
    height, width = ink.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), angle_deg, 1.0)
    rotated = cv2.warpAffine(
        ink,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderValue=0,
    )
    projection = rotated.sum(axis=1)
    return float(((projection[1:] - projection[:-1]) ** 2).sum())


def analyze_skew(image: np.ndarray, max_angle: float = _MAX_ANGLE) -> DeskewEstimate:
    """Return the corrective skew angle in OpenCV convention.

    The search maximises horizontal projection contrast; a page rotated by
    ``+3`` degrees (OpenCV convention) yields approximately ``-3``.
    """
    if image is None or image.size == 0:
        return DeskewEstimate()

    if image.ndim == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    else:
        gray = image
    scale = min(1.0, _MAX_DIMENSION / float(max(gray.shape[:2])))
    if scale < 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = (binary > 0).astype(np.float32)
    if ink.mean() < 1e-5:
        return DeskewEstimate(angle_deg=0.0, confidence=0.0)

    coarse = np.arange(-max_angle, max_angle + 0.001, 0.5)
    best = max(coarse, key=lambda angle: _projection_score(ink, float(angle)))
    fine = np.arange(best - 0.5, best + 0.501, 0.05)
    best = max(fine, key=lambda angle: _projection_score(ink, float(angle)))

    baseline = _projection_score(ink, 0.0)
    score = _projection_score(ink, float(best))
    confidence = 0.0 if baseline <= 0 else max(0.0, (score - baseline) / baseline)
    return DeskewEstimate(
        angle_deg=float(best),
        confidence=float(min(confidence, 1.0)),
    )


def estimate_skew(image: np.ndarray) -> float:
    """Return the residual page skew in degrees.

    Image-only pages are straightened before masking. Text pages skip deskew so
    their text layer is never flattened; box mapping compensates through
    registration instead.
    """
    return analyze_skew(image).angle_deg
