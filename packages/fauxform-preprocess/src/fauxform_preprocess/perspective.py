"""Detect and apply page-boundary perspective correction."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from fauxform_core.perspective import order_quad, perspective_matrix
from fauxform_core.render import pt_to_px, px_to_pt

_MIN_COVERAGE = 0.35
_FULL_COVERAGE = 0.995


@dataclass(frozen=True)
class PerspectiveResult:
    """Detected/manual quad in oriented-frame PDF points."""

    quad: tuple[float, ...] | None = None
    method: str = "off"
    confidence: float = 0.0
    warning: str | None = None

    def to_manifest(self, page: int) -> dict[str, object]:
        return {
            "page": page,
            "method": self.method,
            "confidence": round(self.confidence, 3),
            "quad": list(self.quad) if self.quad is not None else None,
        }


def _quad_coverage(quad: tuple[float, ...], width: int, height: int) -> float:
    points = np.asarray(quad, dtype=np.float64).reshape(4, 2)
    area = abs(
        np.dot(points[:, 0], np.roll(points[:, 1], -1))
        - np.dot(points[:, 1], np.roll(points[:, 0], -1))
    ) / 2.0
    return float(area / (width * height)) if width and height else 0.0


def _plausible_aspect(quad: tuple[float, ...], width: int, height: int) -> bool:
    points = np.asarray(quad, dtype=np.float64).reshape(4, 2)
    top = float(np.linalg.norm(points[1] - points[0]))
    bottom = float(np.linalg.norm(points[2] - points[3]))
    left = float(np.linalg.norm(points[3] - points[0]))
    right = float(np.linalg.norm(points[2] - points[1]))
    quad_ratio = ((top + bottom) / 2.0) / max((left + right) / 2.0, 1e-6)
    image_ratio = width / max(height, 1)
    return 0.5 <= quad_ratio / image_ratio <= 2.0


def detect_page_quad(image: np.ndarray, dpi: int) -> PerspectiveResult:
    """Find the largest plausible four-corner page boundary in an image."""
    if image.size == 0:
        return PerspectiveResult(method="auto", warning="empty page image")
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(
        edges,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:20]:
        area = cv2.contourArea(contour)
        if area < _MIN_COVERAGE * width * height:
            continue
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        try:
            quad = order_quad(approx.reshape(-1).astype(float))
        except ValueError:
            continue
        coverage = _quad_coverage(quad, width, height)
        if coverage < _MIN_COVERAGE:
            continue
        if coverage >= _FULL_COVERAGE:
            return PerspectiveResult(method="auto", confidence=1.0)
        if not _plausible_aspect(quad, width, height):
            continue
        points = tuple(px_to_pt(float(value), dpi) for value in quad)
        return PerspectiveResult(
            quad=points,
            method="auto",
            confidence=min(1.0, coverage),
        )
    return PerspectiveResult(
        method="auto",
        warning="could not detect a page quadrilateral; perspective left unchanged",
    )


def warp_perspective_image(
    image: np.ndarray,
    quad: tuple[float, ...],
    width_pt: float,
    height_pt: float,
    dpi: int,
) -> np.ndarray:
    """Warp ``quad`` (oriented-frame points) onto the full page rectangle."""
    width = max(1, int(round(pt_to_px(width_pt, dpi))))
    height = max(1, int(round(pt_to_px(height_pt, dpi))))
    quad_px = tuple(pt_to_px(float(value), dpi) for value in quad)
    matrix = perspective_matrix(quad_px, float(width), float(height))
    return cv2.warpPerspective(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def manual_perspective(values: list[float]) -> PerspectiveResult:
    """Build a manual quad result, rejecting malformed corners."""
    quad = order_quad(values)
    return PerspectiveResult(quad=quad, method="manual", confidence=1.0)


__all__ = [
    "PerspectiveResult",
    "detect_page_quad",
    "manual_perspective",
    "warp_perspective_image",
]
