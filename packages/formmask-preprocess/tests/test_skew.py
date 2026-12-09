"""Projection-based skew estimation and sign convention."""

from __future__ import annotations

import cv2
import numpy as np

from formmask_preprocess.deskew import analyze_skew, estimate_skew


def _lined_image(height: int = 500, width: int = 700) -> np.ndarray:
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    for y in range(60, height - 40, 40):
        cv2.line(image, (50, y), (width - 50, y), (0, 0, 0), 1)
    return image


def _rotate(image: np.ndarray, angle_deg: float) -> np.ndarray:
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle_deg, 1.0)
    return cv2.warpAffine(
        image, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )


def test_estimate_skew_returns_corrective_angle() -> None:
    upright = _lined_image()
    assert abs(estimate_skew(upright)) < 0.2
    for applied in (3.0, -2.5):
        estimate = analyze_skew(_rotate(upright, applied))
        assert abs(estimate.angle_deg + applied) < 0.25


def test_blank_image_has_zero_skew() -> None:
    estimate = analyze_skew(np.full((200, 300, 3), 255, dtype=np.uint8))
    assert estimate.angle_deg == 0.0
