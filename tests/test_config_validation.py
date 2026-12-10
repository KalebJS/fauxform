"""Config parsing rejects invalid ranges and quoted booleans are honest."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from formmask_core import load_config


def _write(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _base() -> dict:
    return {
        "version": 1,
        "name": "validation",
        "reference": {"pdf": "form.pdf", "page": 1, "dpi": 150},
        "fields": [],
    }


@pytest.mark.parametrize("size", [0, -1, "nan"])
def test_font_size_must_be_positive_and_finite(tmp_path: Path, size) -> None:
    payload = _base()
    payload["fields"] = [
        {
            "name": "field",
            "page": 1,
            "kind": "text",
            "box": [10, 10, 100, 40],
            "generator": {"type": "person_name"},
            "font_size_pt": size,
        }
    ]

    with pytest.raises(ValueError, match="font_size_pt must be positive"):
        load_config(_write(tmp_path, payload))


@pytest.mark.parametrize(
    "search",
    [[1, 2, 3], [1, 2, 0, 10], [1, 2, 10, -1], [1, 2, "x", 10]],
)
def test_anchor_search_must_contain_a_positive_box(tmp_path: Path, search) -> None:
    payload = _base()
    payload["fields"] = [
        {
            "name": "field",
            "page": 1,
            "kind": "text",
            "box": [10, 10, 100, 40],
            "anchor": {"patch": "anchors/field.png", "search": search},
            "generator": {"type": "person_name"},
        }
    ]

    with pytest.raises(ValueError, match="anchor.search"):
        load_config(_write(tmp_path, payload))


def test_search_radius_and_margin_must_be_non_negative(tmp_path: Path) -> None:
    payload = _base()
    payload["defaults"] = {"search_radius": -1}
    with pytest.raises(ValueError, match="search_radius"):
        load_config(_write(tmp_path, payload))

    payload = _base()
    payload["preprocess"] = {"margin_pt": -1}
    with pytest.raises(ValueError, match="margin_pt"):
        load_config(_write(tmp_path, payload))


def test_recognition_confidence_must_be_between_zero_and_one(tmp_path: Path) -> None:
    payload = _base()
    payload["recognition"] = {"min_confidence": 1.5}

    with pytest.raises(ValueError, match="min_confidence"):
        load_config(_write(tmp_path, payload))


def test_quoted_booleans_are_parsed_by_value(tmp_path: Path) -> None:
    payload = _base()
    payload["preprocess"] = {
        "auto_rotate": "false",
        "perspective": "true",
        "crop": "off",
        "deskew": "off",
    }
    payload["recognition"] = {
        "layout_fallback": "false",
        "sequence": [
            {"page_type": "page_1", "repeat": "false", "optional": "true"}
        ],
    }
    payload["pii"] = {"scan_on_run": "false"}
    payload["fields"] = [
        {
            "name": "field",
            "page": 1,
            "kind": "text",
            "box": [10, 10, 100, 40],
            "generator": {"type": "person_name"},
            "verify": "false",
        }
    ]

    config = load_config(_write(tmp_path, payload))

    assert config.fields[0].verify is False
    assert config.preprocess.auto_rotate is False
    assert config.preprocess.perspective is True
    assert config.recognition.layout_fallback is False
    assert config.recognition.sequence[0].repeat is False
    assert config.recognition.sequence[0].optional is True
    assert config.pii.scan_on_run is False
