"""Perspective quad ordering and PageTransform mapping."""

from __future__ import annotations

import numpy as np
import pytest

from fauxform_core import PageTransform, order_quad
from fauxform_core.perspective import (
    invert_homography,
    map_homography,
    perspective_matrix,
)

QUAD = (80.0, 60.0, 520.0, 100.0, 560.0, 740.0, 40.0, 700.0)


def test_order_quad_accepts_shuffled_corners() -> None:
    shuffled = (560.0, 740.0, 80.0, 60.0, 40.0, 700.0, 520.0, 100.0)
    assert order_quad(shuffled) == QUAD


def test_perspective_matrix_maps_quad_to_the_rectangle() -> None:
    matrix = perspective_matrix(QUAD, 600.0, 800.0)
    corners = [
        (80.0, 60.0, 0.0, 0.0),
        (520.0, 100.0, 600.0, 0.0),
        (560.0, 740.0, 600.0, 800.0),
        (40.0, 700.0, 0.0, 800.0),
    ]
    for x, y, expected_x, expected_y in corners:
        actual_x, actual_y = map_homography(matrix, x, y)
        assert actual_x == pytest.approx(expected_x, abs=1e-6)
        assert actual_y == pytest.approx(expected_y, abs=1e-6)

    inverse = invert_homography(matrix)
    x, y = map_homography(inverse, *map_homography(matrix, 300.0, 400.0))
    assert (x, y) == pytest.approx((300.0, 400.0), abs=1e-6)


def test_page_transform_maps_through_perspective_and_round_trips() -> None:
    transform = PageTransform(
        source_width=600.0,
        source_height=800.0,
        perspective_quad=QUAD,
    )

    assert transform.perspective_quad == QUAD
    assert transform.map_point(80.0, 60.0) == pytest.approx((0.0, 0.0), abs=1e-6)
    assert transform.map_point(560.0, 740.0) == pytest.approx((600.0, 800.0), abs=1e-6)

    x, y = transform.unmap_point(*transform.map_point(250.0, 500.0))
    assert (x, y) == pytest.approx((250.0, 500.0), abs=1e-6)

    restored = PageTransform.from_dict(transform.to_dict())
    assert restored.perspective_quad == QUAD
    assert restored.to_dict() == transform.to_dict()


def test_page_transform_orders_quad_values() -> None:
    transform = PageTransform(
        source_width=600.0,
        source_height=800.0,
        perspective_quad=(560.0, 740.0, 80.0, 60.0, 40.0, 700.0, 520.0, 100.0),
    )
    assert transform.perspective_quad == QUAD


def test_page_transform_rejects_bad_quads() -> None:
    with pytest.raises(ValueError):
        PageTransform(perspective_quad=(0.0, 0.0, 1.0, 1.0))
    with pytest.raises(ValueError):
        PageTransform(
            perspective_quad=(0.0, 0.0, 1.0, 0.0, 2.0, 0.0, 3.0, 0.0)
        )


def test_perspective_does_not_change_normalized_size() -> None:
    transform = PageTransform(
        source_width=600.0,
        source_height=800.0,
        crop_box=(10.0, 20.0, 590.0, 780.0),
        perspective_quad=QUAD,
    )
    assert transform.normalized_width == pytest.approx(580.0)
    assert transform.normalized_height == pytest.approx(760.0)
    assert np.isfinite(transform.map_point(300.0, 400.0)).all()
