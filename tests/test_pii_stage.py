"""PII detection, box mapping and accepted-candidate workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from formmask_cli import main as cli_main
from formmask_core import load_config
from formmask_ocr import MissingDependency, get_engine
from formmask_pipeline import (
    accept_candidates,
    build_context,
    run_stage,
    target_box_to_reference,
)
from formmask_registration import Registration


def _config(
    tmp_path: Path,
    pdf: Path,
    *,
    fields: list[dict] | None = None,
    recognition: dict | None = None,
    pii: dict | None = None,
) -> Path:
    path = tmp_path / "pii.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "pii_stage",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": recognition or {},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "pii": pii or {},
                "fields": fields or [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_pii_stage_maps_boxes_accepts_fields_and_masks(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=1,
    )

    result = run_stage("pii", context, detector="regex")
    assert result.ok
    assert result.data["page_type"] == "page_1"
    assert result.metrics["mapped_boxes"] >= 1

    candidates = result.data["candidates"]
    account = next(item for item in candidates if item["pii_type"] == "account")
    assert account["text"] == "1234 5678 9012"
    for key in ("box_source", "box_target", "box_ref"):
        assert len(account[key]) == 4
    # The reference PDF is the input, so the mapped boxes land on the value.
    assert 200 < account["box_ref"][0] < 240
    assert 120 < account["box_ref"][1] < 160
    assert account["box_ref"][2] > account["box_ref"][0]
    assert account["box_ref"][3] > account["box_ref"][1]

    accepted, skipped = accept_candidates(config_path, [account])
    assert skipped == []
    assert accepted[0]["name"] == "pii_account"
    assert accepted[0]["source"] == "auto_pii"
    loaded = load_config(config_path)
    assert loaded.fields[0].pii_type == "account"
    assert loaded.fields[0].source == "auto_pii"

    mask = run_stage(
        "mask",
        build_context(
            input_path=pdf,
            out_dir=tmp_path / "masked",
            config_path=config_path,
            page=1,
        ),
    )
    assert mask.ok, mask.error
    assert mask.data["fields"][0]["old_text"] == "1234 5678 9012"
    output = Path(mask.data["output"])
    doc = pymupdf.open(str(output))
    try:
        text = doc[0].get_text()
    finally:
        doc.close()
    assert "1234 5678 9012" not in text


def test_pii_stage_finds_notes_fixture_inline_names(
    tmp_path: Path,
    notes_base_pdf: Path,
) -> None:
    config_path = (
        Path(__file__).resolve().parents[1] / "examples" / "notes" / "notes.yaml"
    )
    expected = {
        1: {("Kaleb Smith", "Holder name")},
        3: {
            ("Kaleb Smith", "Prepared by"),
            ("Kaleb Smith", "Signature"),
        },
        4: {
            ("Kaleb Smith", "Authorized signer"),
            ("Kaleb Smith", "Signature"),
        },
    }
    for page, labels in expected.items():
        context = build_context(
            input_path=notes_base_pdf,
            out_dir=tmp_path / f"pii-notes-{page}",
            config_path=config_path,
            page=page,
        )
        result = run_stage("pii", context)

        assert result.ok, result.error
        people = {
            (candidate["text"], candidate["label"])
            for candidate in result.data["candidates"]
            if candidate["pii_type"] == "person"
        }
        assert people == labels


def test_pii_stage_without_config_returns_source_boxes(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c.pdf"
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        page=1,
    )

    result = run_stage("pii", context, detector="regex")

    assert result.ok
    assert result.data["page_type"] is None
    assert result.metrics["mapped_boxes"] == 0
    account = next(
        item for item in result.data["candidates"] if item["pii_type"] == "account"
    )
    assert account["box_source"] == account["box"]
    assert len(account["box_source"]) == 4
    assert account["box_ref"] == []


def test_pii_reference_scan_does_not_pin_reference_page(
    tmp_path: Path,
    samples: Path,
) -> None:
    source = pymupdf.open(str(samples / "form4471c.pdf"))
    reference = tmp_path / "two_page_reference.pdf"
    doc = pymupdf.open()
    try:
        doc.new_page(width=612, height=792)
        doc.insert_pdf(source)
        doc.save(str(reference))
    finally:
        doc.close()
        source.close()

    config_path = tmp_path / "reference_scan.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "reference_scan",
                "reference": {"pdf": str(reference), "dpi": 150, "pages": {"page_1": 2}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    context = build_context(
        input_path=reference,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=2,
    )
    result = run_stage(
        "pii",
        context,
        detector="regex",
        scan_source="reference",
    )

    assert result.ok, result.error
    assert result.data["scan_source"] == "reference"
    account = next(
        item for item in result.data["candidates"] if item["pii_type"] == "account"
    )
    assert account["scan_source"] == "reference"
    assert len(account["box_ref"]) == 4
    assert account["box_ref"] == account["box_source"]

    accepted, _ = accept_candidates(config_path, [account])
    # A reference scan has no target page, so the field fans out by page type.
    assert "page" not in accepted[0]
    assert accepted[0]["page_type"] == "page_1"


def test_pii_reference_scan_rejects_an_unknown_page_type(
    tmp_path: Path,
    samples: Path,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=1,
    )

    result = run_stage(
        "pii",
        context,
        detector="regex",
        scan_source="reference",
        page_type="no_such_type",
    )

    assert result.ok is False
    assert "unknown page type 'no_such_type'" in (result.error or "")
    assert result.data["candidates"] == []


def test_cli_pii_scan_source_reference_reaches_the_stage(
    tmp_path: Path,
    samples: Path,
    capsys,
) -> None:
    source = pymupdf.open(str(samples / "form4471c.pdf"))
    reference = tmp_path / "two_page_reference.pdf"
    doc = pymupdf.open()
    try:
        doc.new_page(width=612, height=792)
        doc.insert_pdf(source)
        doc.save(str(reference))
    finally:
        doc.close()
        source.close()

    config_path = tmp_path / "reference_scan.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "reference_scan",
                "reference": {"pdf": str(reference), "dpi": 150, "pages": {"page_1": 2}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert (
        cli_main(
            [
                "stage",
                "pii",
                "--config",
                str(config_path),
                "--input",
                str(reference),
                "--page",
                "2",
                "--detector",
                "regex",
                "--scan-source",
                "reference",
            ]
        )
        == 0
    )
    staged = json.loads(capsys.readouterr().out)
    assert staged["data"]["scan_source"] == "reference"
    account = next(
        item for item in staged["data"]["candidates"] if item["pii_type"] == "account"
    )
    assert account["scan_source"] == "reference"

    assert (
        cli_main(
            [
                "pii",
                "--config",
                str(config_path),
                "--input",
                str(reference),
                "--page",
                "2",
                "--detector",
                "regex",
                "--scan-source",
                "reference",
                "--accept",
                "1",
                "--json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["data"]["scan_source"] == "reference"
    assert "page" not in payload["accepted_fields"][0]
    assert payload["accepted_fields"][0]["page_type"] == "page_1"


def test_reference_pii_acceptance_fans_out_by_page_type(
    tmp_path: Path,
    samples: Path,
    capsys,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = tmp_path / "reference_fanout.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "reference_fanout",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "recognition": {"ocr": "never"},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert (
        cli_main(
            [
                "pii",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--page",
                "1",
                "--detector",
                "regex",
                "--scan-source",
                "reference",
                "--accept",
                "1",
                "--json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    accepted = payload["accepted_fields"][0]
    assert accepted["page_type"] == "page_1"
    assert "page" not in accepted

    loaded = load_config(config_path)
    assert loaded.fields[0].page_type == "page_1"
    assert loaded.fields[0].page_explicit is False


def test_cli_pii_accepts_candidate_into_config(
    tmp_path: Path,
    samples: Path,
    capsys,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)

    assert (
        cli_main(
            [
                "pii",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--page",
                "1",
                "--detector",
                "regex",
                "--accept",
                "1",
                "--json",
            ]
        )
        == 0
    )
    payload = yaml.safe_load(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["accepted_fields"][0]["pii_type"] == "account"
    assert load_config(config_path).fields[0].source == "auto_pii"


def _has_tesseract() -> bool:
    try:
        get_engine("tesseract")
    except MissingDependency:
        return False
    return True


@pytest.mark.skipif(not _has_tesseract(), reason="tesseract is not installed")
def test_pii_stage_maps_external_ocr_boxes(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c_scan.pdf"
    config_path = _config(
        tmp_path,
        pdf,
        recognition={"ocr": "always", "ocr_engine": "tesseract"},
    )
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=1,
    )

    result = run_stage("pii", context, detector="regex")

    assert result.ok, result.error
    assert result.data["text_source"] == "tesseract"
    account = next(
        item for item in result.data["candidates"] if item["pii_type"] == "account"
    )
    assert len(account["box_source"]) == 4
    assert len(account["box_target"]) == 4
    assert len(account["box_ref"]) == 4
    # The scan is registered against itself; the OCR box lands on the value.
    assert account["box_ref"][0] < account["box_ref"][2]
    assert account["box_ref"][1] < account["box_ref"][3]


def test_target_box_to_reference_requires_a_registration_matrix() -> None:
    registration = Registration(
        matrix=None,
        inlier_ratio=0.0,
        inliers=0,
        scale=1.0,
        angle_deg=0.0,
        method="identity-fallback",
        warning="registration failed",
    )
    assert target_box_to_reference([10, 20, 30, 40], registration, 150) == []


def test_pii_stage_does_not_fabricate_box_ref_on_identity_fallback(
    tmp_path: Path,
    samples: Path,
) -> None:
    reference = tmp_path / "blank_reference.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 72), "reference", fontsize=12)
        doc.save(str(reference))
    finally:
        doc.close()

    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, reference)
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=1,
    )

    result = run_stage("pii", context, detector="regex")

    assert result.ok, result.error
    assert result.metrics["mapped_boxes"] == 0
    account = next(
        item for item in result.data["candidates"] if item["pii_type"] == "account"
    )
    assert account["box_ref"] == []
    assert result.data["registration"]["method"] == "identity-fallback"
    assert any("no reference-page boxes" in warning for warning in result.warnings)


def test_pii_stage_uses_configured_detector_options(
    tmp_path: Path,
    samples: Path,
    monkeypatch,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(
        tmp_path,
        pdf,
        pii={
            "detector": "presidio",
            "language": "fr",
            "model": "fr_core_news_lg",
            "min_confidence": 0.5,
        },
    )
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "pii-out",
        config_path=config_path,
        page=1,
    )
    seen: dict = {}

    class FakeDetector:
        name = "presidio"

        def detect(self, text, **kwargs):
            seen["text"] = text
            return []

    def fake_get_detector(kind, **options):
        seen["kind"] = kind
        seen["options"] = options
        return FakeDetector()

    monkeypatch.setattr("formmask_pipeline.pii.get_detector", fake_get_detector)

    result = run_stage("pii", context)

    assert result.ok, result.error
    assert seen["kind"] == "presidio"
    assert seen["options"] == {"language": "fr", "model": "fr_core_news_lg"}
    assert seen["text"]
