"""Multi-page orchestration: routing, per-page registration, masking, manifest v2."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import yaml

from fauxform_cli import main as cli_main
from fauxform_core import load_config
from fauxform_pipeline import fields_for_target_page


def _write_config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _multipage_payload(reference: Path) -> dict:
    return {
        "version": 2,
        "name": "multipage",
        "reference": {
            "pdf": str(reference),
            "dpi": 150,
            "pages": {"summary": 1, "transactions": 2, "signature": 4},
        },
        "recognition": {
            "rules": [
                {
                    "page_type": "summary",
                    "text_any": ["Account summary"],
                    "text_none": ["Transactions"],
                },
                {"page_type": "transactions", "text_any": ["Transactions"]},
                {"page_type": "signature", "text_any": ["Authorized signer"]},
            ],
            "sequence": [
                {"page_type": "summary"},
                {"page_type": "transactions", "repeat": True},
                {"page_type": "signature"},
            ],
            "min_confidence": 0.6,
        },
        "preprocess": {"deskew": "straighten"},
        "fields": [
            {
                "name": "holder_name",
                "page_type": "summary",
                "kind": "text",
                "box": [230, 177, 300, 195],
                "generator": {"type": "person_name", "key": "holder"},
            },
            {
                "name": "account_number",
                "page_type": "summary",
                "kind": "text",
                "box": [230, 207, 320, 225],
                "generator": {"type": "digits", "groups": [4, 4, 4]},
            },
            {
                "name": "current_balance",
                "page_type": "summary",
                "kind": "text",
                "box": [230, 237, 320, 255],
                "generator": {"type": "constant", "value": "$7,777.77"},
            },
            {
                "name": "beginning_balance",
                "page_type": "transactions",
                "kind": "text",
                "box": [230, 147, 300, 165],
                "generator": {"type": "constant", "value": "$9,999.99"},
            },
            {
                "name": "merchant",
                "page_type": "transactions",
                "kind": "text",
                "box": [230, 177, 320, 195],
                "generator": {"type": "company"},
            },
            {
                "name": "signer_name",
                "page_type": "signature",
                "kind": "text",
                "box": [230, 147, 305, 165],
                "generator": {"type": "person_name", "key": "holder"},
            },
            {
                "name": "signature_date",
                "page_type": "signature",
                "kind": "text",
                "box": [230, 177, 320, 195],
                "generator": {"type": "date", "format": "%m/%d/%Y"},
            },
            {
                "name": "signature",
                "page_type": "signature",
                "kind": "region",
                "box": [232, 310, 500, 340],
                "generator": {"type": "signature_scribble"},
                "erase_graphics": "bands",
            },
        ],
    }


def _read_manifest(out: Path) -> dict:
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


def _copy_pages(source: Path, target: Path, pages: list[int]) -> None:
    src = pymupdf.open(str(source))
    out = pymupdf.open()
    try:
        for page in pages:
            out.insert_pdf(src, from_page=page, to_page=page)
        out.save(str(target))
    finally:
        out.close()
        src.close()


def test_page_type_routing_registers_and_masks_each_page(
    tmp_path: Path,
    multipage_pdf: Path,
    multipage_shifted_pdf: Path,
) -> None:
    config_path = _write_config(tmp_path, _multipage_payload(multipage_pdf))
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_shifted_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert record["manifest_version"] == 2
    assert record["page_count"] == 4
    assert len(record["pages"]) == 4
    assert [page["page_type"] for page in record["pages"]] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert [page["reference_page"] for page in record["pages"]] == [1, 2, 2, 4]
    assert [page["status"] for page in record["pages"]] == ["masked"] * 4
    assert record["verify"]["old_removed"] is True

    expected_fields = [
        {"holder_name", "account_number", "current_balance"},
        {"beginning_balance", "merchant"},
        {"beginning_balance", "merchant"},
        {"signer_name", "signature_date", "signature"},
    ]
    for page, names in zip(record["pages"], expected_fields, strict=True):
        assert {row["name"] for row in page["fields"]} == names
        assert all(row["page"] == page["page"] for row in page["fields"])
        assert page["registration"]["method"] != "none"
        assert page["verify"]["status"] == "ok"

    assert len(record["fields"]) == 10
    assert [row["page"] for row in record["fields"]] == [1, 1, 1, 2, 2, 3, 3, 4, 4, 4]

    # Shared generator key keeps holder/signer values consistent.
    holder = next(row for row in record["fields"] if row["name"] == "holder_name")
    signer = next(row for row in record["fields"] if row["name"] == "signer_name")
    assert holder["new_text"] == signer["new_text"]

    # Repeated page types reuse the document value cache.
    balances = [row for row in record["fields"] if row["name"] == "beginning_balance"]
    assert len(balances) == 2
    assert balances[0]["new_text"] == balances[1]["new_text"] == "$9,999.99"

    doc = pymupdf.open(str(out / "multipage_statement_shifted.masked.pdf"))
    try:
        texts = [page.get_text() for page in doc]
    finally:
        doc.close()
    remaining = [
        (old, index)
        for old in (
            "Kaleb Smith",
            "1234 5678 9012",
            "$1,234.56",
            "$2,345.67",
            "Example Store",
            "Second Store",
            "03/15/1985",
        )
        for index, text in enumerate(texts)
        if old in text
    ]
    assert not remaining, remaining


def test_single_page_type_fields_get_page_specific_registration(
    tmp_path: Path,
    text_pdf: Path,
) -> None:
    two_page = tmp_path / "two_page.pdf"
    _copy_pages(text_pdf, two_page, [0, 0])
    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "single-type-two-page",
            "reference": {"pdf": str(text_pdf), "dpi": 150, "pages": {"page_1": 1}},
            "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
            "fields": [
                {
                    "name": "holder_page_1",
                    "page_type": "page_1",
                    "page": 1,
                    "kind": "text",
                    "box": [222, 109, 276, 123],
                    "generator": {"type": "person_name"},
                },
                {
                    "name": "holder_page_2",
                    "page_type": "page_1",
                    "page": 2,
                    "kind": "text",
                    "box": [222, 109, 276, 123],
                    "generator": {"type": "person_name"},
                },
            ],
        },
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(two_page),
                "--out",
                str(out),
                "--seed",
                "3",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert record["page_count"] == 2
    assert [page["page_type"] for page in record["pages"]] == ["page_1", "page_1"]
    assert [page["reference_page"] for page in record["pages"]] == [1, 1]
    assert [row["page"] for row in record["fields"]] == [1, 2]
    assert all(page["registration"]["method"] != "none" for page in record["pages"])
    assert record["verify"]["old_removed"] is True

    doc = pymupdf.open(str(out / "two_page.masked.pdf"))
    try:
        assert all("Kaleb Smith" not in page.get_text() for page in doc)
    finally:
        doc.close()


def test_mixed_text_and_raster_pages_preserve_order(
    tmp_path: Path,
    text_pdf: Path,
    scan_pdf: Path,
) -> None:
    mixed = tmp_path / "mixed.pdf"
    text_doc = pymupdf.open(str(text_pdf))
    scan_doc = pymupdf.open(str(scan_pdf))
    out_doc = pymupdf.open()
    try:
        out_doc.insert_pdf(text_doc, from_page=0, to_page=0)
        out_doc.insert_pdf(scan_doc, from_page=0, to_page=0)
        out_doc.insert_pdf(text_doc, from_page=0, to_page=0)
        out_doc[2].insert_text((72, 720), "THIRD PAGE", fontsize=12)
        out_doc.save(str(mixed))
    finally:
        out_doc.close()
        text_doc.close()
        scan_doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "mixed",
            "reference": {
                "pdf": str(mixed),
                "dpi": 150,
                "pages": {"first": 1, "scan": 2, "third": 3},
            },
            "recognition": {
                "sequence": [
                    {"page_type": "first"},
                    {"page_type": "scan"},
                    {"page_type": "third"},
                ]
            },
            "fields": [
                {
                    "name": "first_name",
                    "page_type": "first",
                    "kind": "text",
                    "box": [222, 109, 276, 123],
                    "generator": {"type": "person_name"},
                },
                {
                    "name": "scan_name",
                    "page_type": "scan",
                    "kind": "blank",
                    "box": [210, 105, 290, 119],
                    "generator": {"type": "blank"},
                },
                {
                    "name": "third_name",
                    "page_type": "third",
                    "kind": "text",
                    "box": [222, 109, 276, 123],
                    "generator": {"type": "person_name"},
                },
            ],
        },
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(mixed),
                "--out",
                str(out),
                "--seed",
                "4",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert record["page_count"] == 3
    assert [page["page_type"] for page in record["pages"]] == ["first", "scan", "third"]
    assert record["pages"][1]["deskew"] is not None
    assert record["verify"]["old_removed"] is True

    doc = pymupdf.open(str(out / "mixed.masked.pdf"))
    try:
        assert doc.page_count == 3
        assert "THIRD PAGE" in doc[2].get_text()
        assert "THIRD PAGE" not in doc[0].get_text()
        assert "Kaleb Smith" not in doc[0].get_text()
        assert "Kaleb Smith" not in doc[2].get_text()
        assert doc[1].get_text().strip() == ""
    finally:
        doc.close()


def test_unrecognized_page_is_recorded_and_left_untouched(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    payload = _multipage_payload(multipage_pdf)
    payload["recognition"] = {
        "rules": [
            {
                "page_type": "summary",
                "text_any": ["Account summary"],
                "text_none": ["Transactions"],
            }
        ],
        "sequence": [],
        "layout_fallback": False,
        "min_confidence": 0.6,
    }
    config_path = _write_config(tmp_path, payload)

    strict_out = tmp_path / "strict"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(strict_out),
                "--seed",
                "1",
            ]
        )
        == 1
    )
    strict_record = _read_manifest(strict_out)
    assert strict_record["verify"]["ok"] is False
    assert strict_record["verify"]["old_removed"] is False
    assert strict_record["verify"]["unrecognized_pages"] == 3
    # Page 1 is the recognized summary (3 checked fields); the 5 transactions
    # and signature fields are unpinned and have no recognized page type.
    assert strict_record["verify"]["fields_checked"] == 8
    assert strict_record["verify"]["fields_failed"] == 5
    assert any(
        "page type could not be determined" in error
        for error in strict_record["verify"]["errors"]
    )

    combined_out = tmp_path / "combined"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(combined_out),
                "--seed",
                "1",
                "--require-page-types",
            ]
        )
        == 1
    )
    combined = _read_manifest(combined_out)
    # The absent page types are already counted by the unrecognized-page
    # policy; the strict page-type policy must not double-count them.
    assert combined["verify"]["fields_checked"] == 8
    assert combined["verify"]["fields_failed"] == 5
    assert combined["verify"]["unrecognized_pages"] == 3
    assert combined["verify"]["absent_page_types"] == 2

    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
                "--seed",
                "1",
                "--allow-unrecognized",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == ["summary", None, None, None]
    for page in record["pages"][1:]:
        assert page["status"] == "unrecognized"
        assert page["fields"] == []
        assert page["registration"] is None
    assert any("page type could not be determined" in warning for warning in record["warnings"])

    doc = pymupdf.open(str(out / "multipage_statement.masked.pdf"))
    try:
        assert "Transactions" in doc[1].get_text()
        assert "Authorized signer" in doc[3].get_text()
    finally:
        doc.close()


def test_explicit_page_pins_field_to_one_target_page(
    tmp_path: Path,
    multipage_pdf: Path,
) -> None:
    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "pinned",
            "reference": {
                "pdf": str(multipage_pdf),
                "dpi": 150,
                "pages": {"summary": 1, "transactions": 2, "signature": 4},
            },
            "recognition": {
                "sequence": [
                    {"page_type": "summary"},
                    {"page_type": "transactions"},
                    {"page_type": "transactions"},
                    {"page_type": "signature"},
                ]
            },
            "fields": [
                {
                    "name": "merchant",
                    "page_type": "transactions",
                    "page": 3,
                    "kind": "text",
                    "box": [230, 177, 320, 195],
                    "generator": {"type": "company"},
                }
            ],
        },
    )
    config = load_config(config_path)
    assert config.fields[0].page_explicit is True
    assert [
        field.name for field in fields_for_target_page(config, 2, "transactions")
    ] == []
    assert [
        field.name for field in fields_for_target_page(config, 3, "transactions")
    ] == ["merchant"]

    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
                "--seed",
                "5",
            ]
        )
        == 0
    )
    record = _read_manifest(out)
    assert [len(page["fields"]) for page in record["pages"]] == [0, 0, 1, 0]
    assert record["fields"][0]["page"] == 3


def test_runnable_multipage_sample_config(tmp_path: Path, multipage_pdf: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    config_path = root / "examples" / "multipage" / "multipage.sample.yaml"
    config = load_config(config_path)
    assert set(config.reference_pages) == {"summary", "transactions", "signature"}

    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
            ]
        )
        == 0
    )
    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert record["verify"]["old_removed"] is True


def test_anchors_and_doctor_use_page_type_reference_pages(
    tmp_path: Path,
    multipage_pdf: Path,
    multipage_shifted_pdf: Path,
    capsys,
) -> None:
    config_path = _write_config(tmp_path, _multipage_payload(multipage_pdf))
    assert cli_main(["anchors", "--config", str(config_path), "--auto"]) == 0
    assert (tmp_path / "anchors" / "holder_name_label.png").exists()
    assert (tmp_path / "anchors" / "signature_label.png").exists()

    assert (
        cli_main(
            [
                "doctor",
                "--config",
                str(config_path),
                "--input",
                str(multipage_shifted_pdf),
                "--page",
                "2",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "page 2: page_type=transactions" in output
    assert "registration:" in output
    assert "beginning_balance" in output


def test_stage_mask_and_verify(tmp_path: Path, multipage_pdf: Path) -> None:
    config_path = _write_config(tmp_path, _multipage_payload(multipage_pdf))
    stage_out = tmp_path / "stage"
    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--page",
                "2",
                "--out",
                str(stage_out),
            ]
        )
        == 0
    )
    stage_pdf = stage_out / "multipage_statement.page2.masked.pdf"
    assert stage_pdf.exists()
    doc = pymupdf.open(str(stage_pdf))
    try:
        assert "Kaleb Smith" in doc[0].get_text()
        assert "$1,234.56" not in doc[1].get_text()
        assert "$2,345.67" in doc[2].get_text()
    finally:
        doc.close()

    run_out = tmp_path / "run"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(multipage_pdf),
                "--out",
                str(run_out),
                "--seed",
                "2",
            ]
        )
        == 0
    )
    assert (
        cli_main(
            [
                "stage",
                "verify",
                "--input",
                str(multipage_pdf),
                "--out",
                str(run_out),
            ]
        )
        == 0
    )
    report = json.loads((run_out / "verify_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["data"]["old_removed"] is True


def test_pinned_field_on_wrong_page_type_fails_verification(tmp_path: Path) -> None:
    pdf = tmp_path / "two_summaries.pdf"
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page(width=400, height=500)
        page.insert_text((50, 100), "Account summary", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "pin-mismatch",
            "reference": {
                "pdf": str(pdf),
                "dpi": 150,
                "pages": {"summary": 1, "detail": 2},
            },
            "recognition": {
                "ocr": "never",
                "rules": [
                    {"page_type": "summary", "text_any": ["Account summary"]},
                    {"page_type": "detail", "text_any": ["Account detail"]},
                ],
            },
            "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
            "fields": [
                {
                    "name": "detail_total",
                    "page_type": "detail",
                    "page": 2,
                    "kind": "text",
                    "box": [50, 85, 200, 110],
                    "generator": {"type": "constant", "value": "$100.00"},
                }
            ],
        },
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 1
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == ["summary", "summary"]
    rows = [row for row in record["fields"] if row["name"] == "detail_total"]
    assert len(rows) == 1
    assert rows[0]["status"] == "page-type-mismatch"
    assert rows[0]["page"] == 2
    assert record["missing_fields"][0]["name"] == "detail_total"
    assert record["verify"]["ok"] is False
    assert any(
        "recognized as 'summary'" in error for error in record["verify"]["errors"]
    )


def test_absent_page_type_warns_for_unpinned_fields(tmp_path: Path) -> None:
    pdf = tmp_path / "summary_only.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((50, 100), "Account summary", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "absent-detail",
            "reference": {
                "pdf": str(pdf),
                "dpi": 150,
                "pages": {"summary": 1, "detail": 1},
            },
            "recognition": {
                "ocr": "never",
                "rules": [
                    {"page_type": "summary", "text_any": ["Account summary"]},
                    {"page_type": "detail", "text_any": ["Account detail"]},
                ],
            },
            "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
            "fields": [
                {
                    "name": "detail_total",
                    "page_type": "detail",
                    "kind": "text",
                    "box": [50, 85, 200, 110],
                    "generator": {"type": "constant", "value": "$100.00"},
                }
            ],
        },
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "1",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert record["fields"] == []
    assert any(
        "page type 'detail' has configured fields but no page" in warning
        for warning in record["warnings"]
    )

    strict_out = tmp_path / "strict"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(strict_out),
                "--seed",
                "1",
                "--require-page-types",
            ]
        )
        == 1
    )
    strict = _read_manifest(strict_out)
    assert strict["verify"]["ok"] is False
    assert strict["verify"]["old_removed"] is False
    assert strict["verify"]["absent_page_types"] == 1
    assert strict["verify"]["fields_checked"] == 1
    assert strict["verify"]["fields_failed"] == 1
    assert any(
        "page type 'detail' has configured fields" in error
        for error in strict["verify"]["errors"]
    )


def test_require_registration_fails_identity_fallback(
    tmp_path: Path,
    text_pdf: Path,
) -> None:
    source = pymupdf.open(str(text_pdf))
    try:
        rect = source[0].rect
    finally:
        source.close()
    target = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    try:
        doc.new_page(width=rect.width, height=rect.height)
        doc.save(str(target))
    finally:
        doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "require-registration",
            "reference": {"pdf": str(text_pdf), "dpi": 150, "pages": {"page_1": 1}},
            "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
            "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
            "fields": [
                {
                    "name": "holder",
                    "page_type": "page_1",
                    "page": 1,
                    "kind": "text",
                    "box": [222, 109, 276, 123],
                    "generator": {"type": "person_name"},
                }
            ],
        },
    )
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(target),
                "--out",
                str(out),
                "--seed",
                "1",
                "--require-registration",
            ]
        )
        == 1
    )

    record = _read_manifest(out)
    assert record["verify"]["ok"] is False
    assert record["verify"]["old_removed"] is False
    assert record["verify"]["registration_failed_pages"] == 1
    assert record["verify"]["fields_checked"] == 1
    assert record["verify"]["fields_failed"] == 1
    assert any(
        "registration quality is insufficient" in error
        for error in record["verify"]["errors"]
    )
    assert record["pages"][0]["verify"]["status"] == "registration-failed"


def test_stage_mask_writes_normalized_output_for_a_page_without_fields(
    tmp_path: Path,
) -> None:
    pdf = tmp_path / "two_types.pdf"
    doc = pymupdf.open()
    try:
        first = doc.new_page(width=400, height=500)
        first.insert_text((50, 100), "Account summary", fontsize=12)
        second = doc.new_page(width=400, height=500)
        second.insert_text((50, 100), "Account detail", fontsize=12)
        doc.save(str(pdf))
    finally:
        doc.close()

    config_path = _write_config(
        tmp_path,
        {
            "version": 2,
            "name": "stage-no-fields",
            "reference": {
                "pdf": str(pdf),
                "dpi": 150,
                "pages": {"summary": 1, "detail": 2},
            },
            "recognition": {
                "ocr": "never",
                "rules": [
                    {"page_type": "summary", "text_any": ["Account summary"]},
                    {"page_type": "detail", "text_any": ["Account detail"]},
                ],
            },
            "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
            "fields": [
                {
                    "name": "summary_total",
                    "page_type": "summary",
                    "kind": "text",
                    "box": [50, 85, 200, 110],
                    "generator": {"type": "constant", "value": "$100.00"},
                }
            ],
        },
    )
    out = tmp_path / "stage"

    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--page",
                "2",
                "--out",
                str(out),
            ]
        )
        == 0
    )

    report = json.loads((out / "mask_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["metrics"]["field_count"] == 0
    output = Path(report["data"]["output"])
    assert output.exists()
    masked = pymupdf.open(str(output))
    try:
        assert masked.page_count == 2
    finally:
        masked.close()
