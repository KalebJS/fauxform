"""Realistic IRS/USCIS fixtures: text, hybrid image, and scanned paths."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf
import pytest

from fauxform_cli import main as cli_main
from fauxform_core import load_config
from fauxform_pipeline import build_context, run_stage
from samples.fetch_templates import TEMPLATE_SOURCES
from samples.real_forms import (
    FORM_BY_KEY,
    Scan,
    scan_path,
    variant_fills,
    variant_path,
)

ROOT = Path(__file__).parent.parent
EXAMPLES = ROOT / "examples" / "real_forms"

_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def _normalize(value: str) -> str:
    return _NON_ALNUM.sub("", value.casefold())


def _manifest(out: Path) -> dict:
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


@pytest.mark.parametrize("name", sorted(TEMPLATE_SOURCES))
def test_vendored_template_matches_pinned_hash(name: str) -> None:
    path = ROOT / "samples" / "templates" / name
    assert path.exists()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == TEMPLATE_SOURCES[name][1]


EXPECTED_TYPES = {
    "w9": {"form": 1, "instructions": 5},
    "w4": {
        "employee": 1,
        "instructions": 1,
        "multiple_jobs": 1,
        "deductions": 1,
        "tables": 1,
    },
    "i9": {
        "employee": 1,
        "lists": 1,
        "preparer": 1,
        "reverification": 1,
    },
}


@pytest.mark.parametrize(
    ("key", "suffix"),
    [
        ("w9", None),
        ("w9", "alt"),
        ("w4", None),
        ("w4", "alt"),
        ("i9", None),
        ("i9", "alt"),
    ],
)
def test_realistic_filled_form(
    tmp_path: Path,
    samples: Path,
    key: str,
    suffix: str | None,
) -> None:
    form = FORM_BY_KEY[key]
    expected_types = EXPECTED_TYPES[key]
    config_path = EXAMPLES / f"{key}.yaml"
    input_path = variant_path(form, suffix)
    out = tmp_path / f"{key}-{suffix or 'primary'}"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config_path),
                "--input",
                str(input_path),
                "--out",
                str(out),
                "--seed",
                "11",
                "--require-page-types",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert record["verify"]["ok"] is True
    assert record["verify"]["old_removed"] is True
    assert record["verify"]["fields_failed"] == 0
    assert record["page_count"] == sum(expected_types.values())
    assert Counter(page["page_type"] for page in record["pages"]) == expected_types

    config = load_config(config_path)
    rows = {row["name"]: row for row in record["fields"]}
    assert set(rows) == {field.name for field in config.fields}
    for field in config.fields:
        row = rows[field.name]
        assert row["status"] not in {
            "unknown",
            "outside-page",
            "degenerate-box",
        }, row
        assert not row["status"].endswith("failed"), row
        if field.kind == "text":
            assert row["new_text"], row

    output = out / record["output"]
    doc = pymupdf.open(output)
    try:
        assert doc.page_count == record["page_count"]
        assert all(list(page.widgets()) == [] for page in doc)
        page_text = [page.get_text() for page in doc]
    finally:
        doc.close()

    fills = {fill.key: fill for fill in variant_fills(form, suffix)}
    specs = {field.name: field for field in form.fields}
    for name, row in rows.items():
        spec = specs[name]
        old_value = "".join(fills[key].value for key in spec.fills)
        normalized = _normalize(old_value)
        if len(normalized) < 5:
            continue
        if normalized.isdigit() and len(normalized) < 8:
            continue
        assert normalized not in _normalize(page_text[row["page"] - 1]), (
            f"{name}: old value remains on page {row['page']}"
        )


def test_w9_boxes_report_clean_old_text(tmp_path: Path, samples: Path, w9_pdf: Path) -> None:
    """Boxes should land on values, not the adjacent printed labels."""
    out = tmp_path / "w9"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLES / "w9.yaml"),
                "--input",
                str(w9_pdf),
                "--out",
                str(out),
                "--seed",
                "11",
            ]
        )
        == 0
    )
    rows = {row["name"]: row for row in _manifest(out)["fields"]}
    assert rows["holder_name"]["old_text"] == "Xavier Blake"
    assert rows["business_name"]["old_text"] == "Northwind Analytics LLC"
    assert rows["street_address"]["old_text"] == "4821 Cedar Ridge Road"
    assert rows["city_state_zip"]["old_text"] == "Portland, OR 97205"
    assert rows["llc_classification"]["old_text"] == "P"
    assert _normalize(rows["ssn"]["old_text"]) == "987654321"
    assert _normalize(rows["ein"]["old_text"]) == "456789012"


@pytest.mark.parametrize(
    "scan",
    FORM_BY_KEY["w9"].scans,
    ids=lambda scan: Path(scan.output).stem,
)
def test_w9_scan_transforms(tmp_path: Path, scan: Scan) -> None:
    out = tmp_path / Path(scan.output).stem
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLES / "w9_scan.yaml"),
                "--input",
                str(scan_path(scan)),
                "--out",
                str(out),
                "--seed",
                "11",
                "--require-page-types",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert record["verify"]["ok"] is True
    assert record["verify"]["old_removed"] is True
    page = record["pages"][0]
    assert page["page_type"] == scan.page_type
    assert page["deskew"]["angle_deg"] == pytest.approx(scan.angle_deg, abs=0.4)
    assert page["registration"]["scale"] == pytest.approx(scan.scale, abs=0.02)
    text_fields = [field for field in page["fields"] if field["kind"] == "text"]
    assert text_fields
    assert all(field["status"] == "replaced-raster" for field in text_fields)

    source = pymupdf.open(scan_path(scan))
    try:
        assert source[0].get_text().strip() == ""
    finally:
        source.close()

    output = pymupdf.open(out / record["output"])
    try:
        assert output[0].get_text().strip() == ""
    finally:
        output.close()


def test_i9_scan_transform(tmp_path: Path) -> None:
    scan = FORM_BY_KEY["i9"].scans[0]
    out = tmp_path / "i9-scan"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLES / "i9_scan.yaml"),
                "--input",
                str(scan_path(scan)),
                "--out",
                str(out),
                "--seed",
                "11",
                "--require-page-types",
            ]
        )
        == 0
    )

    record = _manifest(out)
    assert record["verify"]["ok"] is True
    assert record["verify"]["old_removed"] is True
    page = record["pages"][0]
    assert page["page_type"] == "employee"
    assert page["deskew"]["angle_deg"] == pytest.approx(scan.angle_deg, abs=0.4)
    assert page["registration"]["scale"] == pytest.approx(scan.scale, abs=0.02)
    text_fields = [field for field in page["fields"] if field["kind"] == "text"]
    assert text_fields
    assert all(field["status"] == "replaced-raster" for field in text_fields)

    output = pymupdf.open(out / record["output"])
    try:
        assert output[0].get_text().strip() == ""
    finally:
        output.close()


def test_i9_entity_keys_keep_identity_coherent(tmp_path: Path, i9_pdf: Path) -> None:
    out = tmp_path / "i9-entities"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLES / "i9.yaml"),
                "--input",
                str(i9_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
                "--require-page-types",
            ]
        )
        == 0
    )
    rows = {row["name"]: row for row in _manifest(out)["fields"]}

    assert rows["employee_first_name"]["new_text"] == rows["rehire_first_name"]["new_text"]
    assert rows["employee_last_name"]["new_text"] == rows["rehire_last_name"]["new_text"]
    assert rows["employer_representative"]["new_text"].startswith(
        rows["rehire_representative"]["new_text"] + ","
    )

    email = rows["employee_email"]["new_text"]
    assert rows["employee_first_name"]["new_text"].lower() in email
    assert rows["employee_last_name"]["new_text"].lower() in email

    assert rows["preparer_first_name"]["new_text"] != rows["employee_first_name"]["new_text"]
    assert rows["employee_other_last_names"]["new_text"] != rows["employee_last_name"]["new_text"]


def test_realistic_i9_pii_scan(tmp_path: Path, i9_pdf: Path) -> None:
    context = build_context(
        input_path=i9_pdf,
        out_dir=tmp_path / "pii",
        config_path=EXAMPLES / "i9.yaml",
        page=1,
    )
    result = run_stage("pii", context, detector="forms")
    assert result.ok, result.error

    candidates = result.data["candidates"]
    assert all(len(item["box_ref"]) == 4 for item in candidates)
    entities = {item["key"]: item for item in result.data["entities"]}
    assert {"employee", "employer_rep", "employer_org"} <= set(entities)
    assert entities["employee"]["kind"] == "person"
    assert {
        member["entity_role"] for member in entities["employee"]["members"]
    } >= {"first_name", "last_name", "email"}
    by_type: dict[str, set[str]] = {}
    for item in candidates:
        by_type.setdefault(item["pii_type"], set()).add(item["text"])

    assert by_type["last_name"] >= {"Blake", "Hart"}
    assert by_type["first_name"] == {"Xavier"}
    assert by_type["middle_initial"] == {"A"}
    assert by_type["address"] >= {
        "4821 Cedar Ridge Road",
        "900 Market Street, San Francisco, CA 94103",
    }
    assert by_type["apt"] == {"4B"}
    assert by_type["city"] == {"Portland"}
    assert by_type["state"] == {"OR"}
    assert by_type["zip"] == {"97205"}
    assert by_type["ssn"] == {"9 8 7 6 5 4 3 2 1"}
    assert by_type["email"] == {"xavier.blake@example.com"}
    assert by_type["phone"] == {"503-555-0147"}
    assert by_type["person"] >= {
        "Xavier Blake",
        "Quincy Hart, HR Manager",
        "Quincy Hart",
    }
    assert by_type["company"] == {"Northwind Analytics LLC"}
    assert {"03/15/1985", "12/10/2026", "12/11/2026"} <= by_type["date"]

    email = next(item for item in candidates if item["pii_type"] == "email")
    assert 260 < email["box_ref"][0] < 270
    assert 220 < email["box_ref"][1] < 230
