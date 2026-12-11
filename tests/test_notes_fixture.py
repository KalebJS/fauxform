"""Notes packet fixtures and the sequence-repeat recognition baseline."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from test_multipage import _copy_pages, _read_manifest

from formmask_cli import main as cli_main
from formmask_core import load_config

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "notes" / "notes.yaml"

FIVE_PAGE_TYPES = ["summary", "transactions", "notes", "signature", "attachment"]
SEVEN_PAGE_TYPES = [
    "summary",
    "transactions",
    "notes",
    "notes",
    "notes",
    "signature",
    "attachment",
]


@pytest.mark.parametrize(
    ("name", "page_count"),
    [
        ("notes_base.pdf", 5),
        ("notes_long.pdf", 7),
        ("notes_headers.pdf", 7),
        ("notes_fallback.pdf", 6),
        ("notes_typed.pdf", 5),
        ("notes_text.pdf", 5),
    ],
)
def test_notes_fixture_shapes(samples: Path, name: str, page_count: int) -> None:
    doc = pymupdf.open(str(samples / "generated" / name))
    try:
        assert doc.page_count == page_count
        assert doc[2].get_text().strip()
    finally:
        doc.close()


def test_handwritten_notes_body_is_image_backed(notes_base_pdf: Path) -> None:
    doc = pymupdf.open(str(notes_base_pdf))
    try:
        page = doc[2]
        text = page.get_text()
        assert page.get_images()
        assert "Notes" in text
        assert "Prepared by" in text
        # The handwritten body never enters the text layer.
        assert "Dana Brooks" not in text
    finally:
        doc.close()


def test_typed_notes_body_is_rasterized(notes_typed_pdf: Path) -> None:
    doc = pymupdf.open(str(notes_typed_pdf))
    try:
        page = doc[2]
        text = page.get_text()
        assert page.get_images()
        assert "Dana Brooks" not in text
    finally:
        doc.close()


def test_text_notes_variant_keeps_a_text_layer(notes_text_pdf: Path) -> None:
    doc = pymupdf.open(str(notes_text_pdf))
    try:
        page = doc[2]
        text = page.get_text()
        assert not page.get_images()
        assert "Dana Brooks" in text
    finally:
        doc.close()


def test_notes_example_config_declares_dynamic_notes() -> None:
    config = load_config(EXAMPLE)
    assert config.reference_pages == {
        "summary": 1,
        "transactions": 2,
        "notes": 3,
        "signature": 4,
        "attachment": 5,
    }
    parse = config.raw["parse"]
    assert parse["pages"]["notes"]["mode"] == "dynamic"
    assert parse["pages"]["notes"]["action"] == "redact_all"
    assert parse["pages"]["notes"]["region"] == [36.0, 90.0, 576.0, 740.0]
    assert parse["fallback"]["mode"] == "off"
    notes_entry = next(
        entry for entry in config.recognition.sequence if entry.page_type == "notes"
    )
    assert notes_entry.repeat is True
    assert config.recognition.labels["notes"] == [
        "Notes",
        "Additional information",
    ]


@pytest.mark.parametrize(
    ("fixture", "expected_types"),
    [
        ("notes_base_pdf", FIVE_PAGE_TYPES),
        ("notes_long_pdf", SEVEN_PAGE_TYPES),
        ("notes_headers_pdf", SEVEN_PAGE_TYPES),
    ],
)
def test_sequence_repeat_assigns_notes_continuations(
    tmp_path: Path,
    request: pytest.FixtureRequest,
    fixture: str,
    expected_types: list[str],
) -> None:
    pdf = request.getfixturevalue(fixture)
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLE),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "7",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == expected_types
    assert record["verify"]["ok"] is True

    notes_pages = [
        page["page"] for page in record["pages"] if page["page_type"] == "notes"
    ]
    prepared_by = [
        row["page"] for row in record["fields"] if row["name"] == "notes_prepared_by"
    ]
    assert prepared_by == notes_pages

    # Static notes fields stay pinned to the first notes page while the
    # unpinned prepared-by field follows every continuation page.
    assert [row["page"] for row in record["fields"] if row["name"] == "notes_date"] == [3]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "notes_signature"
    ] == [3]

    # Pages after the notes block are still routed by their own page type.
    assert [
        row["page"] for row in record["fields"] if row["name"] == "signature_signer"
    ] == [len(expected_types) - 1]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "attachment_reference"
    ] == [len(expected_types)]


def test_sequence_repeat_handles_one_extra_notes_page(
    tmp_path: Path,
    notes_long_pdf: Path,
) -> None:
    one_extra = tmp_path / "notes_one.pdf"
    _copy_pages(notes_long_pdf, one_extra, [0, 1, 2, 3, 5, 6])
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLE),
                "--input",
                str(one_extra),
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
        "notes",
        "notes",
        "signature",
        "attachment",
    ]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "notes_prepared_by"
    ] == [3, 4]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "signature_signer"
    ] == [5]
    assert [
        row["page"] for row in record["fields"] if row["name"] == "attachment_reference"
    ] == [6]


def test_extra_unrecognized_page_is_reported_as_unmatched(
    tmp_path: Path,
    notes_fallback_pdf: Path,
) -> None:
    out = tmp_path / "out"

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(EXAMPLE),
                "--input",
                str(notes_fallback_pdf),
                "--out",
                str(out),
                "--seed",
                "7",
                "--allow-unrecognized",
            ]
        )
        == 0
    )

    record = _read_manifest(out)
    assert [page["page_type"] for page in record["pages"]] == [
        *FIVE_PAGE_TYPES,
        None,
    ]
    fallback = record["pages"][-1]
    assert fallback["recognition"]["method"] == "unmatched"
    assert fallback["status"] == "unrecognized"
    assert fallback["fields"] == []
