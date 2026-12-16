"""Tests for the unified config schema."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fauxform_core import load_config


def _write(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def test_config_parses_page_templates_recognition_and_preprocess(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {
                "pdf": "statement.pdf",
                "dpi": 150,
                "pages": {"summary": 1, "transactions": 2, "signature": 3},
            },
            "recognition": {
                "ocr": "auto",
                "ocr_engine": "tesseract",
                "ocr_min_chars": 12,
                "ocr_language": "deu",
                "rules": [
                    {
                        "page_type": "summary",
                        "text_any": ["Account summary"],
                        "text_none": ["Transactions"],
                    }
                ],
                "sequence": [
                    "summary",
                    {"page_type": "transactions", "repeat": True},
                    {"page_type": "signature", "optional": True},
                ],
                "labels": {
                    "summary": ["Account summary"],
                    "transactions": ["Transactions", "Transaction detail"],
                },
                "page_map": {2: "transactions", 3: "transactions"},
                "layout_fallback": False,
                "min_confidence": 0.7,
            },
            "preprocess": {
                "auto_rotate": False,
                "crop": "off",
                "deskew": "rotate-back",
                "perspective": True,
                "margin_pt": 12,
            },
            "pii": {
                "detector": "presidio",
                "language": "fr",
                "model": "fr_core_news_lg",
                "min_confidence": 0.55,
                "scan_on_run": True,
                "entity_match_threshold": 0.72,
            },
            "fields": [
                {
                    "name": "holder_name",
                    "page_type": "summary",
                    "kind": "text",
                    "box": [10, 20, 100, 40],
                    "generator": {"type": "person_name"},
                },
                {
                    "name": "txn_note",
                    "page_type": "transactions",
                    "page": 9,
                    "kind": "text",
                    "box": [10, 20, 100, 40],
                    "generator": {"type": "constant", "value": "x"},
                    "source": "auto_pii",
                    "pii_type": "email",
                    "confidence": 0.91,
                },
            ],
        },
    )

    config = load_config(path)

    assert config.version == 2
    assert config.reference_pages == {
        "summary": 1,
        "transactions": 2,
        "signature": 3,
    }
    assert config.page_template("summary") is not None
    assert config.page_template("summary").reference_page == 1
    assert config.recognition.ocr == "auto"
    assert config.recognition.ocr_engine == "tesseract"
    assert config.recognition.ocr_min_chars == 12
    assert config.recognition.ocr_language == "deu"
    assert config.recognition.layout_fallback is False
    assert config.recognition.min_confidence == 0.7
    assert config.recognition.page_map == {2: "transactions", 3: "transactions"}
    assert config.recognition.labels == {
        "summary": ["Account summary"],
        "transactions": ["Transactions", "Transaction detail"],
    }
    assert config.recognition.rules[0].text_none == ["Transactions"]
    assert [entry.page_type for entry in config.recognition.sequence] == [
        "summary",
        "transactions",
        "signature",
    ]
    assert config.recognition.sequence[1].repeat is True
    assert config.recognition.sequence[2].optional is True
    assert config.preprocess.auto_rotate is False
    assert config.preprocess.crop == "off"
    assert config.preprocess.deskew == "rotate-back"
    assert config.preprocess.perspective is True
    assert config.preprocess.margin_pt == 12
    assert config.pii.detector == "presidio"
    assert config.pii.language == "fr"
    assert config.pii.model == "fr_core_news_lg"
    assert config.pii.min_confidence == 0.55
    assert config.pii.scan_on_run is True
    assert config.pii.entity_match_threshold == 0.72

    holder = config.fields[0]
    assert holder.page_type == "summary"
    assert holder.page == 1
    assert holder.page_explicit is False
    assert config.fields_for_page_type("summary") == [holder]

    txn = config.fields[1]
    assert txn.page == 9
    assert txn.page_explicit is True
    assert txn.source == "auto_pii"
    assert txn.pii_type == "email"
    assert txn.confidence == 0.91


def test_page_map_must_reference_a_configured_page_type(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {
                "pdf": "statement.pdf",
                "pages": {"summary": 1, "signature": 2},
            },
            "recognition": {"page_map": {2: "transactions"}},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="unknown page type"):
        load_config(path)


def test_rule_page_types_must_be_configured(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "recognition": {
                "rules": [{"page_type": "transactions", "text_any": ["Transactions"]}]
            },
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="recognition.rules.*unknown page type"):
        load_config(path)


def test_sequence_page_types_must_be_configured(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "recognition": {"sequence": ["summary", "transactions"]},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="recognition.sequence.*unknown page type"):
        load_config(path)


def test_label_page_types_must_be_configured(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "recognition": {"labels": {"transactions": ["Transactions"]}},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="recognition.labels.*unknown page type"):
        load_config(path)


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        ({"summary": []}, "non-empty list"),
        ({"summary": "Account summary"}, "non-empty list"),
        ({"summary": ["Summary", "  "]}, "non-empty strings"),
    ],
)
def test_recognition_labels_require_non_empty_heading_lists(
    tmp_path: Path,
    labels: dict,
    message: str,
) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "recognition": {"labels": labels},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_ocr_always_cannot_use_the_native_engine(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "statement",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "recognition": {"ocr": "always", "ocr_engine": "native"},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="cannot be native"):
        load_config(path)


def test_version_one_is_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 1,
            "name": "legacy",
            "reference": {"pdf": "legacy.pdf", "page": 1, "dpi": 150},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="version 1 configs are no longer supported"):
        load_config(path)


def test_version_two_is_required(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "name": "missing-version",
            "reference": {"pdf": "form.pdf", "pages": {"page_1": 1}},
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="version is required and must be 2"):
        load_config(path)


def test_default_crop_is_content(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            {
                "version": 2,
                "name": "statement",
                "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
                "fields": [],
            },
        )
    )
    assert config.preprocess.crop == "content"


def test_default_pii_detector_is_forms(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            {
                "version": 2,
                "name": "statement",
                "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
                "fields": [],
            },
        )
    )
    assert config.pii.detector == "forms"
    assert config.pii.entity_match_threshold == 0.8


def test_invalid_entity_match_threshold_is_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "bad-threshold",
            "reference": {"pdf": "statement.pdf", "pages": {"summary": 1}},
            "pii": {"entity_match_threshold": 1.2},
            "fields": [],
        },
    )
    with pytest.raises(ValueError, match="entity_match_threshold"):
        load_config(path)


def test_reference_page_is_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "mixed",
            "reference": {
                "pdf": "statement.pdf",
                "page": 1,
                "dpi": 150,
                "pages": {"summary": 1, "detail": 2},
            },
            "fields": [],
        },
    )

    with pytest.raises(ValueError, match="reference.page is no longer supported"):
        load_config(path)


def _preprocess_config(
    tmp_path: Path,
    *,
    defaults: dict | None = None,
    preprocess: dict | None = None,
) -> Path:
    payload: dict = {
        "version": 2,
        "name": "preprocess",
        "reference": {"pdf": "x.pdf", "pages": {"page_1": 1}},
        "fields": [],
    }
    if defaults is not None:
        payload["defaults"] = defaults
    if preprocess is not None:
        payload["preprocess"] = preprocess
    return _write(tmp_path, payload)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (False, "off"),
        (True, "straighten"),
        (None, "straighten"),
        ("false", "off"),
        ("TRUE", "straighten"),
        ("AUTO", "straighten"),
        ("Straighten", "straighten"),
        ("rotate_back", "rotate-back"),
        ("OFF", "off"),
    ],
)
def test_deskew_values_are_coerced(
    tmp_path: Path,
    value: object,
    expected: str,
) -> None:
    config = load_config(
        _preprocess_config(tmp_path, defaults={"deskew": value})
    )
    assert config.preprocess.deskew == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (False, "off"),
        (True, "content"),
        (None, "content"),
        ("false", "off"),
        ("TRUE", "content"),
        ("AUTO", "content"),
        ("Content", "content"),
        ("OFF", "off"),
    ],
)
def test_crop_values_are_coerced(
    tmp_path: Path,
    value: object,
    expected: str,
) -> None:
    config = load_config(
        _preprocess_config(tmp_path, defaults={"crop": value})
    )
    assert config.preprocess.crop == expected


def test_preprocess_values_override_defaults(tmp_path: Path) -> None:
    config = load_config(
        _preprocess_config(
            tmp_path,
            defaults={"crop": "off", "deskew": "off"},
            preprocess={"crop": "content", "deskew": "rotate-back"},
        )
    )
    assert config.preprocess.crop == "content"
    assert config.preprocess.deskew == "rotate-back"


def test_null_preprocess_value_falls_back_to_defaults(tmp_path: Path) -> None:
    config = load_config(
        _preprocess_config(
            tmp_path,
            defaults={"crop": "content", "deskew": "off"},
            preprocess={"crop": None, "deskew": None},
        )
    )
    assert config.preprocess.crop == "content"
    assert config.preprocess.deskew == "off"


@pytest.mark.parametrize("key", ["crop", "deskew"])
def test_invalid_preprocess_values_are_rejected(tmp_path: Path, key: str) -> None:
    path = _preprocess_config(tmp_path, preprocess={key: "sideways"})
    with pytest.raises(ValueError, match=f"preprocess.{key}"):
        load_config(path)


def test_multipage_example_parses() -> None:
    path = Path(__file__).resolve().parents[1] / "examples" / "multipage" / "multipage.example.yaml"

    config = load_config(path)

    assert config.version == 2
    assert set(config.reference_pages) == {"summary", "transactions", "signature"}
    assert {field.page_type for field in config.fields} == {"summary", "signature"}


def test_field_page_type_is_required(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "reference": {"pdf": "x.pdf", "pages": {"summary": 1}},
            "fields": [
                {
                    "name": "untyped",
                    "page": 1,
                    "kind": "text",
                    "box": [0, 0, 1, 1],
                    "generator": {"type": "blank"},
                }
            ],
        },
    )

    with pytest.raises(ValueError, match="must declare page_type"):
        load_config(path)


@pytest.mark.parametrize("page_type", ["", "  ", 3])
def test_field_page_type_must_be_non_empty(
    tmp_path: Path,
    page_type: object,
) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "reference": {"pdf": "x.pdf", "pages": {"summary": 1}},
            "fields": [
                {
                    "name": "untyped",
                    "page_type": page_type,
                    "kind": "text",
                    "box": [0, 0, 1, 1],
                    "generator": {"type": "blank"},
                }
            ],
        },
    )

    with pytest.raises(ValueError, match="non-empty page_type"):
        load_config(path)


def test_default_reference_page_prefers_page_1_then_first(tmp_path: Path) -> None:
    config = load_config(
        _write(
            tmp_path,
            {
                "version": 2,
                "reference": {
                    "pdf": "x.pdf",
                    "pages": {"summary": 2, "page_1": 3},
                },
                "fields": [],
            },
        )
    )
    assert config.default_reference_page == 3

    config = load_config(
        _write(
            tmp_path,
            {
                "version": 2,
                "reference": {
                    "pdf": "x.pdf",
                    "pages": {"summary": 2, "detail": 4},
                },
                "fields": [],
            },
        )
    )
    assert config.default_reference_page == 2


def test_unknown_page_type_is_rejected(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "reference": {"pdf": "x.pdf", "pages": {"summary": 1}},
            "fields": [
                {
                    "name": "bad",
                    "page_type": "missing",
                    "kind": "text",
                    "box": [0, 0, 1, 1],
                    "generator": {"type": "blank"},
                }
            ],
        },
    )

    with pytest.raises(ValueError, match="Unknown page_type"):
        load_config(path)


@pytest.mark.parametrize(
    "box",
    [
        [200, 200, 100, 100],
        [10, 10, 10, 40],
        [10, 10, 40, 10],
        [float("inf"), 10, 40, 40],
        [float("nan"), 10, 40, 40],
    ],
)
def test_inverted_or_degenerate_boxes_are_rejected(tmp_path: Path, box: list) -> None:
    path = _write(
        tmp_path,
        {
            "version": 2,
            "name": "bad-box",
            "reference": {"pdf": "form.pdf", "pages": {"page_1": 1}},
            "fields": [
                {
                    "name": "bad",
                    "page_type": "page_1",
                    "page": 1,
                    "kind": "text",
                    "box": box,
                    "generator": {"type": "person_name"},
                }
            ],
        },
    )
    with pytest.raises(ValueError, match="positive width|finite|numeric"):
        load_config(path)


def _entity_config(fields: list[dict]) -> dict:
    return {
        "version": 2,
        "name": "entity-config",
        "reference": {"pdf": "form.pdf", "pages": {"page_1": 1}},
        "fields": fields,
    }


def test_template_generator_requires_key_and_known_attributes(tmp_path: Path) -> None:
    missing_key = _write(
        tmp_path,
        _entity_config(
            [
                {
                    "name": "display",
                    "page_type": "page_1",
                    "kind": "text",
                    "box": [10, 10, 100, 30],
                    "generator": {"type": "template", "template": "{first} {last}"},
                }
            ]
        ),
    )
    with pytest.raises(ValueError, match="must declare a non-empty generator.key"):
        load_config(missing_key)

    unknown = _write(
        tmp_path,
        _entity_config(
            [
                {
                    "name": "display",
                    "page_type": "page_1",
                    "kind": "text",
                    "box": [10, 10, 100, 30],
                    "generator": {
                        "type": "template",
                        "key": "employee",
                        "template": "{nickname}",
                    },
                }
            ]
        ),
    )
    with pytest.raises(ValueError, match="unknown entity attribute 'nickname'"):
        load_config(unknown)


def test_template_generator_accepts_valid_attributes(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _entity_config(
            [
                {
                    "name": "display",
                    "page_type": "page_1",
                    "kind": "text",
                    "box": [10, 10, 100, 30],
                    "generator": {
                        "type": "template",
                        "key": "employee",
                        "template": "{last}, {first} · {date:%m/%d/%Y}",
                    },
                }
            ]
        ),
    )
    config = load_config(path)
    assert config.fields[0].generator["key"] == "employee"


def test_keyed_dates_must_share_age_options(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _entity_config(
            [
                {
                    "name": "dob",
                    "page_type": "page_1",
                    "kind": "text",
                    "box": [10, 10, 100, 30],
                    "generator": {
                        "type": "date",
                        "key": "signature_date",
                        "min_age": 18,
                        "max_age": 90,
                    },
                },
                {
                    "name": "other",
                    "page_type": "page_1",
                    "kind": "text",
                    "box": [10, 40, 100, 60],
                    "generator": {
                        "type": "date",
                        "key": "signature_date",
                        "min_age": 21,
                        "max_age": 65,
                    },
                },
            ]
        ),
    )
    with pytest.raises(ValueError, match="must use the same min_age/max_age"):
        load_config(path)
