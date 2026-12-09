"""PageTransform mapping and serialization."""

from __future__ import annotations

import math

import pytest

from formmask_core.schemas import PageTransform


def assert_point_close(actual: tuple[float, float], expected: tuple[float, float]) -> None:
    assert actual[0] == pytest.approx(expected[0], abs=1e-6)
    assert actual[1] == pytest.approx(expected[1], abs=1e-6)


def test_identity_preserves_points_and_boxes() -> None:
    transform = PageTransform(source_width=612, source_height=792)
    assert transform.is_identity
    assert transform.map_point(10, 20) == (10.0, 20.0)
    assert transform.unmap_point(10, 20) == (10.0, 20.0)
    assert transform.map_box([1, 2, 30, 40]) == [1.0, 2.0, 30.0, 40.0]


def test_clockwise_quarter_turns_map_and_unmap() -> None:
    transform = PageTransform(rotation_deg=90, source_width=600, source_height=800)
    assert transform.normalized_width == 800
    assert transform.normalized_height == 600
    assert_point_close(transform.map_point(0, 0), (800, 0))
    assert_point_close(transform.map_point(600, 800), (0, 600))
    for point in ((0, 0), (123.4, 567.8), (600, 800)):
        assert_point_close(transform.unmap_point(*transform.map_point(*point)), point)

    assert PageTransform(rotation_deg=180, source_width=600, source_height=800).normalized_width == 600
    assert PageTransform(rotation_deg=270, source_width=600, source_height=800).normalized_height == 600


def test_crop_and_deskew_round_trip() -> None:
    transform = PageTransform(
        rotation_deg=90,
        crop_box=(20, 30, 700, 500),
        deskew_deg=-2.5,
        source_width=600,
        source_height=800,
    )
    assert transform.normalized_width == 680
    assert transform.normalized_height == 470
    for point in ((0, 0), (100, 200), (600, 800)):
        mapped = transform.map_point(*point)
        assert_point_close(transform.unmap_point(*mapped), point)


def test_map_box_returns_axis_aligned_bounds() -> None:
    transform = PageTransform(
        rotation_deg=90,
        crop_box=(10, 20, 310, 420),
        source_width=600,
        source_height=800,
    )
    box = transform.map_box([100, 500, 200, 560])
    assert box[0] < box[2] and box[1] < box[3]
    assert box[0] >= 0 and box[1] >= 0
    assert box[2] <= 300 and box[3] <= 400


def test_transform_serializes_and_ignores_extra_keys() -> None:
    transform = PageTransform(
        rotation_deg=270,
        crop_box=(1, 2, 101, 202),
        deskew_deg=1.25,
        source_width=612,
        source_height=792,
    )
    raw = transform.to_dict()
    raw["future_key"] = "ignored"
    restored = PageTransform.from_dict(raw)
    assert restored == transform
    assert restored.normalized_width == pytest.approx(100)
    assert restored.normalized_height == pytest.approx(200)


def test_invalid_rotation_is_rejected() -> None:
    with pytest.raises(ValueError, match="multiple of 90"):
        PageTransform(rotation_deg=45, source_width=600, source_height=800)


def test_deskew_rotation_matches_opencv_convention() -> None:
    transform = PageTransform(deskew_deg=90, source_width=200, source_height=100)
    x, y = transform.map_point(0, 0)
    assert x == pytest.approx(50)
    assert y == pytest.approx(150)
    assert_point_close(transform.unmap_point(x, y), (0, 0))
    assert math.isclose(transform.map_point(100, 50)[0], 100, abs_tol=1e-6)
