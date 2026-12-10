"""Verification guards: missing pages, page-count drift and out-of-range pages."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from formmask_cli import main as cli_main
from formmask_core import load_config
from formmask_masking import MaskedDocument, PageMaskResult, verify_document


def _two_page_pdf(path: Path) -> None:
    doc = pymupdf.open()
    for index in range(2):
        page = doc.new_page(width=400, height=500)
        page.insert_text((50, 80), f"page {index + 1}", fontsize=12)
    doc.save(str(path))
    doc.close()


def test_verify_skips_pixel_measurement_when_render_shapes_differ(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.pdf"
    output = tmp_path / "output.pdf"
    _two_page_pdf(source)

    doc = pymupdf.open()
    try:
        page = doc.new_page(width=500, height=600)
        page.insert_text((60, 90), "page 1", fontsize=12)
        doc.new_page(width=500, height=600)
        doc.save(str(output))
    finally:
        doc.close()

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "page_one",
                "kind": "text",
                "box_target": [50, 70, 160, 100],
                "old_text": "page 1",
                "new_text": "replacement",
                "status": "replaced",
                "verify": True,
            }
        ],
    )
    report = verify_document(source, output, masked, 2)

    assert any("render shapes differ" in warning for warning in report.warnings)
    # Pixel differences are not measured when the shapes differ.
    assert report.pages[1]["changed_outside_fields"] == 0.0


def test_verify_skips_pixel_measurement_when_every_field_opts_out(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.pdf"
    output = tmp_path / "output.pdf"
    _two_page_pdf(source)

    doc = pymupdf.open()
    try:
        page = doc.new_page(width=500, height=600)
        page.insert_text((60, 90), "page 1", fontsize=12)
        doc.new_page(width=500, height=600)
        doc.save(str(output))
    finally:
        doc.close()

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "page_one",
                "kind": "text",
                "box_target": [50, 70, 160, 100],
                "old_text": "page 1",
                "new_text": "replacement",
                "status": "replaced",
                "verify": False,
            }
        ],
    )
    report = verify_document(source, output, masked, 2)

    assert report.ok is True
    assert report.pages[1]["status"] == "ok"
    assert not any("pixel verification could not run" in warning for warning in report.warnings)


def test_verify_fails_on_output_page_count_mismatch(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _two_page_pdf(source)
    output = tmp_path / "short.pdf"
    doc = pymupdf.open(str(source))
    try:
        doc.delete_page(1)
        doc.save(str(output))
    finally:
        doc.close()

    report = verify_document(source, output, MaskedDocument(), 2)
    assert report.ok is False
    assert report.summary["ok"] is False
    assert report.summary["old_removed"] is False
    assert any("page count" in error for error in report.errors)


def test_verify_fails_for_missing_output_page_with_fields(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _two_page_pdf(source)
    output = tmp_path / "short.pdf"
    doc = pymupdf.open(str(source))
    try:
        doc.delete_page(1)
        doc.save(str(output))
    finally:
        doc.close()

    masked = MaskedDocument()
    masked.page_results[1] = PageMaskResult(
        page=2,
        fields=[
            {
                "name": "page_two_field",
                "kind": "text",
                "box_target": [50, 70, 150, 90],
                "old_text": "page 2",
                "new_text": "replacement",
                "status": "replaced",
                "verify": True,
            }
        ],
    )

    report = verify_document(source, output, masked, 2, page_numbers=[2])
    assert report.ok is False
    assert report.pages[2]["status"] == "missing-output-page"
    assert report.pages[2]["old_removed"] is False
    assert report.pages[2]["fields_failed"] == 1


def test_stage_verify_out_of_range_page_fails(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _two_page_pdf(source)
    out = tmp_path / "run"
    out.mkdir()
    output = out / "source.masked.pdf"
    output.write_bytes(source.read_bytes())
    record = {
        "manifest_version": 2,
        "input": source.name,
        "input_path": str(source.resolve()),
        "output": output.name,
        "page_count": 2,
        "pages": [{"page": 1, "fields": []}, {"page": 2, "fields": []}],
        "fields": [],
        "deskew": [],
        "warnings": [],
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert (
        cli_main(
            [
                "stage",
                "verify",
                "--input",
                str(source),
                "--out",
                str(out),
                "--page",
                "99",
            ]
        )
        == 1
    )


def test_stage_verify_fails_on_a_truncated_v2_manifest(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    doc = pymupdf.open()
    for index in range(3):
        page = doc.new_page(width=400, height=500)
        page.insert_text((50, 80), f"page {index + 1}", fontsize=12)
    doc.save(str(source))
    doc.close()

    out = tmp_path / "run"
    out.mkdir()
    output = out / "source.masked.pdf"
    output.write_bytes(source.read_bytes())
    record = {
        "manifest_version": 2,
        "input": source.name,
        "input_path": str(source.resolve()),
        "output": output.name,
        "page_count": 3,
        "pages": [{"page": 1, "fields": []}],
        "fields": [],
        "deskew": [],
        "warnings": [],
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert (
        cli_main(
            [
                "stage",
                "verify",
                "--input",
                str(source),
                "--out",
                str(out),
            ]
        )
        == 1
    )
    result = json.loads((out / "verify_report.json").read_text(encoding="utf-8"))
    assert result["ok"] is False
    assert result["data"]["pages"]["2"]["status"] == "missing-manifest-page"
    assert result["data"]["pages"]["3"]["status"] == "missing-manifest-page"


def test_stage_verify_prefers_exact_input_path_over_same_basename(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "a" / "source.pdf"
    source.parent.mkdir()
    _two_page_pdf(source)
    other = tmp_path / "b" / "source.pdf"
    other.parent.mkdir()
    _two_page_pdf(other)
    out = tmp_path / "run"
    out.mkdir()
    output = out / "source.masked.pdf"
    output.write_bytes(source.read_bytes())

    def record(input_path: Path, output_name: str) -> dict:
        return {
            "manifest_version": 2,
            "input": input_path.name,
            "input_path": str(input_path.resolve()),
            "output": output_name,
            "page_count": 2,
            "pages": [{"page": 1, "fields": []}, {"page": 2, "fields": []}],
            "fields": [],
            "deskew": [],
            "warnings": [],
        }

    (out / "manifest.jsonl").write_text(
        json.dumps(record(other, "missing.masked.pdf"))
        + "\n"
        + json.dumps(record(source, output.name))
        + "\n",
        encoding="utf-8",
    )

    import formmask_pipeline.document as document_module
    from formmask_masking import VerifyReport

    monkeypatch.setattr(
        document_module, "verify_document", lambda *args, **kwargs: VerifyReport()
    )

    assert (
        cli_main(
            [
                "stage",
                "verify",
                "--input",
                str(source),
                "--out",
                str(out),
            ]
        )
        == 0
    )


def test_stage_verify_refuses_ambiguous_basename_only_records(
    tmp_path: Path, capsys
) -> None:
    source = tmp_path / "a" / "source.pdf"
    source.parent.mkdir()
    _two_page_pdf(source)
    out = tmp_path / "run"
    out.mkdir()
    output = out / "source.masked.pdf"
    output.write_bytes(source.read_bytes())
    record = {
        "manifest_version": 2,
        "input": source.name,
        "output": output.name,
        "page_count": 2,
        "pages": [{"page": 1, "fields": []}, {"page": 2, "fields": []}],
        "fields": [],
        "deskew": [],
        "warnings": [],
    }
    (out / "manifest.jsonl").write_text(
        json.dumps(record) + "\n" + json.dumps(record) + "\n", encoding="utf-8"
    )

    assert (
        cli_main(
            [
                "stage",
                "verify",
                "--input",
                str(source),
                "--out",
                str(out),
            ]
        )
        == 1
    )
    assert "ambiguous manifest records" in capsys.readouterr().out


def test_stage_verify_selects_an_exact_path_among_duplicate_basenames(
    tmp_path: Path, capsys
) -> None:
    first = tmp_path / "a" / "source.pdf"
    second = tmp_path / "b" / "source.pdf"
    for path in (first, second):
        path.parent.mkdir()
        _two_page_pdf(path)

    out = tmp_path / "run"
    out.mkdir()
    for source, name in ((first, "a.masked.pdf"), (second, "b.masked.pdf")):
        (out / name).write_bytes(source.read_bytes())

    base = {
        "manifest_version": 2,
        "input": "source.pdf",
        "page_count": 2,
        "pages": [{"page": 1, "fields": []}, {"page": 2, "fields": []}],
        "fields": [],
        "deskew": [],
        "warnings": [],
    }
    (out / "manifest.jsonl").write_text(
        json.dumps({**base, "input_path": str(first.resolve()), "output": "a.masked.pdf"})
        + "\n"
        + json.dumps({**base, "input_path": str(second.resolve()), "output": "b.masked.pdf"})
        + "\n",
        encoding="utf-8",
    )

    assert (
        cli_main(
            ["stage", "verify", "--input", str(first), "--out", str(out)]
        )
        == 0
    )
    printed = capsys.readouterr().out
    assert "a.masked.pdf" in printed
    assert "b.masked.pdf" not in printed


def test_run_fails_when_anchor_cannot_be_located(
    tmp_path: Path, samples: Path
) -> None:
    pdf = samples / "form4471c_scan.pdf"
    config = tmp_path / "missing_anchor.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "missing-anchor",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "holder_name",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "anchor": {
                            "patch": "anchors/does-not-exist.png",
                            "search": [70, 105, 70, 20],
                        },
                        "box": [222, 109, 276, 123],
                        "generator": {"type": "person_name"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config),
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

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["fields"][0]["status"].startswith("anchor-missing")
    assert record["fields"][0]["box_target"] is None
    assert record["pages"][0]["status"] == "masking-failed"
    assert record["verify"]["ok"] is False
    assert record["verify"]["fields_failed"] == 1
    assert any("could not be located" in error for error in record["verify"]["errors"])

    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config),
                "--input",
                str(pdf),
                "--page",
                "1",
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 1
    )


def test_run_exits_nonzero_for_field_outside_page(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c_scan.pdf"
    config = tmp_path / "outside.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "outside",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "outside",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "blank",
                        "box": [5000, 5000, 5010, 5010],
                        "generator": {"type": "blank"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config),
                "--input",
                str(pdf),
                "--out",
                str(tmp_path / "out"),
                "--seed",
                "1",
            ]
        )
        == 1
    )

    record = json.loads(
        (tmp_path / "out" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["fields"][0]["status"].startswith("outside-page")
    assert record["pages"][0]["status"] == "masking-failed"
    assert record["verify"]["ok"] is False

    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config),
                "--input",
                str(pdf),
                "--page",
                "1",
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 1
    )


def test_run_fails_when_field_targets_a_missing_page(tmp_path: Path) -> None:
    pdf = tmp_path / "one_page.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((50, 100), "SECRET", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    config = tmp_path / "missing_page.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "missing-page",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "secret",
                        "page_type": "page_1",
                        "page": 2,
                        "kind": "text",
                        "box": [45, 85, 150, 110],
                        "generator": {"type": "person_name"},
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    out = tmp_path / "out"
    assert (
        cli_main(
            ["run", "--config", str(config), "--input", str(pdf), "--out", str(out), "--seed", "1"]
        )
        == 1
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    rows = [row for row in record["fields"] if row["name"] == "secret"]
    assert len(rows) == 1
    assert rows[0]["status"] == "page-not-present"
    assert rows[0]["page"] == 2
    assert record["missing_fields"][0]["name"] == "secret"
    assert record["verify"]["ok"] is False
    assert record["verify"]["fields_checked"] == 1
    assert record["verify"]["fields_failed"] == 1
    assert any("target page 2 is not present" in error for error in record["verify"]["errors"])


def test_field_page_must_be_positive(tmp_path: Path) -> None:
    pdf = tmp_path / "page_zero.pdf"
    doc = pymupdf.open()
    doc.new_page(width=400, height=500)
    doc.save(str(pdf))
    doc.close()

    for page_number in (0, -1):
        config = tmp_path / f"page_{page_number}.yaml"
        config.write_text(
            yaml.safe_dump(
                {
                    "version": 2,
                    "name": "bad-page",
                    "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                    "fields": [
                        {
                            "name": "bad",
                            "page_type": "page_1",
                            "page": page_number,
                            "kind": "text",
                            "box": [10, 10, 100, 40],
                            "generator": {"type": "person_name"},
                        }
                    ],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="page must be an integer >= 1"):
            load_config(config)


def test_verify_false_does_not_suppress_structural_failures(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.pdf"
    _two_page_pdf(source)
    output = tmp_path / "output.pdf"
    output.write_bytes(source.read_bytes())

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "missing",
                "kind": "text",
                "box_target": None,
                "status": "anchor-missing",
                "verify": False,
            },
            {
                "name": "outside",
                "kind": "text",
                "box_target": [5000, 5000, 5010, 5010],
                "status": "outside-page",
                "verify": False,
            },
            {
                "name": "overlay",
                "kind": "overlay_image",
                "box_target": [10, 10, 50, 50],
                "status": "overlay-missing",
                "verify": False,
            },
            {
                "name": "degenerate",
                "kind": "region",
                "box_target": [],
                "status": "degenerate-box",
                "verify": False,
            },
        ],
    )

    report = verify_document(source, output, masked, 2, page_numbers=[1])
    assert report.ok is False
    assert report.pages[1]["ok"] is False
    assert report.pages[1]["fields_checked"] == 4
    assert report.pages[1]["fields_failed"] == 4
    assert report.summary["fields_checked"] == 4
    assert report.summary["fields_failed"] == 4
    assert all(
        str(row["status"]).endswith("-verify-failed")
        for row in masked.page_results[0].fields
    )


def test_verify_false_still_skips_content_checks(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _two_page_pdf(source)
    output = tmp_path / "output.pdf"
    output.write_bytes(source.read_bytes())

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "replaced",
                "kind": "text",
                "box_target": [50, 70, 160, 100],
                "old_text": "page 1",
                "new_text": "replacement",
                "status": "replaced",
                "verify": False,
            }
        ],
    )

    # The box still contains the old text, but verify: false opts out of the
    # text/ink checks; there is no structural failure to report.
    report = verify_document(source, output, masked, 2, page_numbers=[1])
    assert report.ok is True
    assert report.pages[1]["fields_checked"] == 0


def test_verify_fails_when_pixel_measurement_is_unavailable(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((50, 80), "old value", fontsize=12)
    doc.save(str(source))
    doc.close()

    output = tmp_path / "output.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=430, height=520)
    page.insert_text((50, 80), "replacement", fontsize=12)
    doc.save(str(output))
    doc.close()

    masked = MaskedDocument()
    masked.page_results[0] = PageMaskResult(
        page=1,
        fields=[
            {
                "name": "field",
                "kind": "text",
                "box_target": [40, 60, 200, 100],
                "old_text": "old value",
                "new_text": "replacement",
                "status": "replaced",
                "verify": True,
            }
        ],
    )

    report = verify_document(source, output, masked, 1)
    assert report.ok is False
    assert report.pages[1]["ok"] is False
    assert report.pages[1]["status"] == "verification-failed"
    assert any(
        "pixel verification could not run" in warning for warning in report.warnings
    )
