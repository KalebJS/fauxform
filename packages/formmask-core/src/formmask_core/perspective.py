"""Perspective quad ordering and homography helpers."""

from __future__ import annotations

from typing import Iterable

import numpy as np


def _as_points(values: Iterable[float]) -> np.ndarray:
    points = np.asarray(list(values), dtype=np.float64)
    if points.size != 8:
        raise ValueError(f"quad must have 8 values, got {points.size}")
    if not np.all(np.isfinite(points)):
        raise ValueError("quad values must be finite")
    points = points.reshape(4, 2)
    if len(np.unique(points, axis=0)) != 4:
        raise ValueError("quad corners must be distinct")
    return points


def _polygon_area(points: np.ndarray) -> float:
    x = points[:, 0]
    y = points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def order_quad(values: Iterable[float]) -> tuple[float, ...]:
    """Return corners ordered top-left, top-right, bottom-right, bottom-left.

    Works for convex page quads with moderate rotation.  Corners are chosen by
    the usual ``x + y`` / ``y - x`` extrema and must be unique.
    """
    points = _as_points(values)
    total = points[:, 0] + points[:, 1]
    delta = points[:, 1] - points[:, 0]
    indices = [
        int(np.argmin(total)),
        int(np.argmin(delta)),
        int(np.argmax(total)),
        int(np.argmax(delta)),
    ]
    if len(set(indices)) != 4:
        raise ValueError("quad corners are ambiguous")
    ordered = points[indices]
    if _polygon_area(ordered) <= 1e-6:
        raise ValueError("quad has no area")
    return tuple(float(value) for value in ordered.reshape(-1))


def perspective_matrix(
    quad: Iterable[float],
    width: float,
    height: float,
) -> np.ndarray:
    """Map an ordered quad to the rectangle ``(0, 0, width, height)``."""
    if width <= 0 or height <= 0:
        raise ValueError("perspective destination must be positive")
    points = _as_points(quad)
    destination = np.array(
        [[0.0, 0.0], [width, 0.0], [width, height], [0.0, height]],
        dtype=np.float64,
    )
    rows: list[list[float]] = []
    values: list[float] = []
    for (x, y), (u, v) in zip(points, destination):
        rows.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        values.append(u)
        rows.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        values.append(v)
    coefficients = np.linalg.solve(np.asarray(rows), np.asarray(values))
    return np.append(coefficients, 1.0).reshape(3, 3)


def map_homography(
    matrix: np.ndarray,
    x: float,
    y: float,
) -> tuple[float, float]:
    denominator = matrix[2, 0] * x + matrix[2, 1] * y + matrix[2, 2]
    if abs(denominator) < 1e-12:
        raise ValueError("point maps to infinity under the perspective transform")
    return (
        (matrix[0, 0] * x + matrix[0, 1] * y + matrix[0, 2]) / denominator,
        (matrix[1, 0] * x + matrix[1, 1] * y + matrix[1, 2]) / denominator,
    )


def invert_homography(matrix: np.ndarray) -> np.ndarray:
    return np.linalg.inv(matrix)


__all__ = [
    "invert_homography",
    "map_homography",
    "order_quad",
    "perspective_matrix",
]
