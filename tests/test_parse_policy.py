"""Parse policy config validation, defaults and the notes example."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from formmask_core import ParseFallback, load_config

ROOT = Path(__file__).resolve().parents[1]
NOTES_EXAMPLE = ROOT / "examples" / "notes" / "notes.yaml"


def _write(
    tmp_path: Path,
    *,
    parse: dict | None = None,
    fields: list[dict] | None = None,
    pages: dict | None = None,
) -> Path:
    config = {
        "version": 2,
        "name": "parse-test",
        "reference": {
            "pdf": "missing.pdf",
            "dpi": 150,
            "pages": pages or {"notes": 1},
        },
        "fields": fields or [],
    }
    if parse is not None:
        config["parse"] = parse
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def _field(**overrides) -> dict:
    field = {
        "name": "holder",
        "page_type": "notes",
        "kind": "text",
        "box": [10, 10, 100, 30],
        "generator": {"type": "person_name"},
    }
    field.update(overrides)
    return field


def test_absent_parse_block_means_static(tmp_path: Path) -> None:
    config = load_config(_write(tmp_path))
    assert config.parse_policies == {}
    assert config.parse_fallback == ParseFallback()
    assert config.parse_policy("notes") is None


def test_parse_policy_defaults(tmp_path: Path) -> None:
    config = load_config(_write(tmp_path, parse={"pages": {"notes": {}}}))
    policy = config.parse_policy("notes")
    assert policy is not None
    assert policy.mode == "dynamic"
    assert policy.action == "redact_all"
    assert policy.redaction_style == "bar"
    assert policy.region is None
    assert policy.ocr == "auto"
    assert policy.ocr_engine is None
    assert policy.detectors == ["forms", "regex"]
    assert policy.types is None
    assert policy.min_ocr_words == 5
    assert policy.low_ocr_ink_fraction == 0.01
    assert policy.on_low_ocr == "redact_all"


def test_parse_policy_accepts_a_full_block(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            parse={
                "pages": {
                    "notes": {
                        "mode": "dynamic",
                        "action": "redact_detected",
                        "redaction_style": "erase",
                        "region": [36, 90, 576, 740],
                        "ocr": "always",
                        "ocr_engine": "RapidOCR",
                        "detectors": ["forms", "regex", "presidio"],
                        "types": ["person", "phone", "custom"],
                        "min_confidence": 0.7,
                        "min_ocr_confidence": 0.55,
                        "min_ocr_words": 3,
                        "low_ocr_ink_fraction": 0.02,
                        "on_low_ocr": "fail",
                    }
                }
            },
        )
    )
    policy = config.parse_policy("notes")
    assert policy is not None
    assert policy.action == "redact_detected"
    assert policy.redaction_style == "erase"
    assert policy.region == [36.0, 90.0, 576.0, 740.0]
    assert policy.ocr == "always"
    assert policy.ocr_engine == "rapidocr"
    assert policy.detectors == ["forms", "regex", "presidio"]
    assert policy.types == ["person", "phone", "custom"]
    assert policy.min_confidence == 0.7
    assert policy.min_ocr_confidence == 0.55
    assert policy.min_ocr_words == 3
    assert policy.low_ocr_ink_fraction == 0.02
    assert policy.on_low_ocr == "fail"


def test_parse_fallback_parses(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            parse={
                "fallback": {
                    "mode": "dynamic",
                    "action": "redact_all",
                    "redaction_style": "erase",
                    "region": [10, 20, 500, 700],
                }
            },
        )
    )
    assert config.parse_fallback.mode == "dynamic"
    assert config.parse_fallback.action == "redact_all"
    assert config.parse_fallback.redaction_style == "erase"
    assert config.parse_fallback.region == [10.0, 20.0, 500.0, 700.0]


def test_unquoted_yaml_off_still_means_off(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        "version: 2\n"
        "name: parse-test\n"
        "reference:\n"
        "  pdf: missing.pdf\n"
        "  dpi: 150\n"
        "  pages: {notes: 1}\n"
        "parse:\n"
        "  fallback:\n"
        "    mode: off\n",
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.parse_fallback.mode == "off"


def test_parse_pages_must_reference_configured_page_types(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown page type 'missing'"):
        load_config(_write(tmp_path, parse={"pages": {"missing": {}}}))


def test_parse_page_mode_must_be_dynamic(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="mode must be 'dynamic'"):
        load_config(_write(tmp_path, parse={"pages": {"notes": {"mode": "static"}}}))


def test_parse_page_rejects_per_page_fallback(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="fallback is not allowed"):
        load_config(
            _write(
                tmp_path,
                parse={"pages": {"notes": {"fallback": {"mode": "dynamic"}}}},
            )
        )


def test_parse_page_rejects_reserved_fallback_page_type(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="reserved page type '_fallback'"):
        load_config(_write(tmp_path, parse={"pages": {"_fallback": {}}}))


def test_reference_page_rejects_reserved_fallback_page_type(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="reserved page type '_fallback'"):
        load_config(_write(tmp_path, pages={"_fallback": 1}))


@pytest.mark.parametrize(
    ("region", "message"),
    [
        ([1, 2, 3], "4 values"),
        ("nope", "list of 4 numbers"),
        ([1, 2, 1, 4], "positive width and height"),
        ([1, 2, 3, float("inf")], "finite"),
    ],
)
def test_parse_region_validation(
    tmp_path: Path,
    region: object,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        load_config(
            _write(
                tmp_path,
                parse={"pages": {"notes": {"region": region}}},
            )
        )


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"action": "erase"}, "action must be"),
        ({"redaction_style": "none"}, "redaction_style must be"),
        ({"on_low_ocr": "skip"}, "on_low_ocr must be"),
        ({"min_confidence": 1.5}, "between 0 and 1"),
        ({"min_ocr_confidence": -0.1}, "between 0 and 1"),
        ({"min_ocr_words": 0}, "positive integer"),
        ({"low_ocr_ink_fraction": 1.5}, "between 0 and 1"),
        ({"detectors": []}, "detectors must be a non-empty list"),
        ({"detectors": ["bogus"]}, "detectors must be"),
        ({"types": []}, "types must be a non-empty list"),
        ({"types": ["person", ""]}, "types entries must be non-empty"),
        ({"ocr": "sometimes"}, "ocr must be auto/never/always"),
        ({"ocr_engine": "magic"}, "ocr_engine must be"),
        ({"ocr": "always", "ocr_engine": "native"}, "cannot be native"),
    ],
)
def test_parse_page_value_validation(
    tmp_path: Path,
    entry: dict,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        load_config(
            _write(
                tmp_path,
                parse={"pages": {"notes": entry}},
            )
        )


@pytest.mark.parametrize(
    ("fallback", "message"),
    [
        ({"mode": "static"}, "mode must be off/dynamic"),
        ({"action": "redact_detected"}, "action must be redact_all"),
        ({"redaction_style": "none"}, "redaction_style must be"),
        ({"region": [10, 10, 10, 20]}, "positive width and height"),
    ],
)
def test_parse_fallback_validation(
    tmp_path: Path,
    fallback: dict,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        load_config(_write(tmp_path, parse={"fallback": fallback}))


def test_bar_redaction_style_is_allowed_on_region_and_blank(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            fields=[
                _field(name="region_field", kind="region", redaction_style="bar"),
                _field(name="blank_field", kind="blank", redaction_style="bar"),
            ],
        )
    )
    assert [field.redaction_style for field in config.fields] == ["bar", "bar"]


@pytest.mark.parametrize("kind", ["text", "overlay_image"])
def test_bar_redaction_style_is_rejected_for_text_and_overlay(
    tmp_path: Path,
    kind: str,
) -> None:
    with pytest.raises(ValueError, match="only supported for kind region/blank"):
        load_config(
            _write(
                tmp_path,
                fields=[_field(kind=kind, redaction_style="bar")],
            )
        )


@pytest.mark.parametrize("source", ["manual", "auto_pii", "runtime_parse", "runtime_pii"])
def test_field_source_values(tmp_path: Path, source: str) -> None:
    config = load_config(_write(tmp_path, fields=[_field(source=source)]))
    assert config.fields[0].source == source


def test_field_source_rejects_unknown_values(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="source must be"):
        load_config(_write(tmp_path, fields=[_field(source="guess")]))


def test_notes_example_config_parses_the_redact_all_policy() -> None:
    config = load_config(NOTES_EXAMPLE)
    policy = config.parse_policy("notes")
    assert policy is not None
    assert policy.action == "redact_all"
    assert policy.redaction_style == "bar"
    assert policy.region == [36.0, 90.0, 576.0, 740.0]
    assert policy.ocr == "always"
    assert policy.ocr_engine == "rapidocr"
    assert config.parse_fallback.mode == "off"
