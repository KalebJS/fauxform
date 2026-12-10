"""PII scanning during a normal run produces a review queue, not fields."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import yaml

from formmask_cli import main as cli_main
from formmask_core import load_config


def _pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((140, 100), "ACCOUNT 1234 5678 9012", fontsize=12)
    page.insert_text((140, 140), "Email: alice@example.com", fontsize=12)
    doc.save(str(path))
    doc.close()


def _config(tmp_path: Path, pdf: Path, *, scan_on_run: bool) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "pii_run",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "pii": {"scan_on_run": scan_on_run, "detector": "regex"},
                "fields": [
                    {
                        "name": "account",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [135, 80, 305, 115],
                        "generator": {
                            "type": "digits",
                            "groups": [4, 4, 4, 4],
                            "separator": " ",
                        },
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _run(config: Path, pdf: Path, out: Path) -> int:
    return cli_main(
        [
            "run",
            "--config",
            str(config),
            "--input",
            str(pdf),
            "--out",
            str(out),
            "--seed",
            "3",
        ]
    )


def test_run_scans_pii_into_a_review_queue(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _pdf(pdf)
    config = _config(tmp_path, pdf, scan_on_run=True)
    out = tmp_path / "out"

    assert _run(config, pdf, out) == 0

    record = json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    candidates = record["pii_candidates"]
    email = next(item for item in candidates if item["pii_type"] == "email")
    assert email["text"] == "alice@example.com"
    assert len(email["box_ref"]) == 4
    assert record["pages"][0]["pii_candidates"] == candidates

    queue = [
        json.loads(line)
        for line in (out / "pii_queue.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {item["pii_type"] for item in queue} >= {"email", "account"}
    assert all(item["input"] == "form.pdf" for item in queue)
    assert all(len(item["box_ref"]) == 4 for item in queue)
    assert all(item["config"] == str(config.resolve()) for item in queue)

    # The queue is advisory: the unconfigured email stays in the output until
    # the reviewer explicitly accepts it as a field.
    masked = pymupdf.open(str(out / "form.masked.pdf"))
    try:
        assert "alice@example.com" in masked[0].get_text()
    finally:
        masked.close()

    # Accepting the queue writes fields without rescanning the PDF.
    assert (
        cli_main(
            [
                "pii",
                "--config",
                str(config),
                "--queue",
                str(out / "pii_queue.jsonl"),
                "--accept",
                "all",
            ]
        )
        == 0
    )
    updated = load_config(config)
    accepted = [field for field in updated.fields if field.source == "auto_pii"]
    assert {field.pii_type for field in accepted} >= {"email", "account"}
    assert all(field.page == 1 for field in accepted)
    assert all(len(field.box) == 4 for field in accepted)


def test_run_without_scan_writes_no_queue(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _pdf(pdf)
    config = _config(tmp_path, pdf, scan_on_run=False)
    out = tmp_path / "out"

    assert _run(config, pdf, out) == 0

    record = json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["pii_candidates"] == []
    assert not (out / "pii_queue.jsonl").exists()


def test_run_scans_labeled_fields_with_default_detector(tmp_path: Path) -> None:
    pdf = tmp_path / "labeled.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((100, 100), "Last Name", fontsize=12)
    page.insert_text((100, 120), "Blake", fontsize=12)
    page.insert_text((100, 160), "City or Town", fontsize=12)
    page.insert_text((100, 180), "Portland", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    config = tmp_path / "labeled.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "pii_labeled",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "pii": {"scan_on_run": True},
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"

    assert _run(config, pdf, out) == 0

    queue = [
        json.loads(line)
        for line in (out / "pii_queue.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    found = {(item["pii_type"], item["text"]) for item in queue}
    assert ("last_name", "Blake") in found
    assert ("city", "Portland") in found
    assert all(len(item["box_ref"]) == 4 for item in queue)


def test_run_scans_pii_on_page_without_configured_fields(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _pdf(pdf)
    config = tmp_path / "no_fields.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "pii_no_fields",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "pii": {"scan_on_run": True, "detector": "regex"},
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"

    assert _run(config, pdf, out) == 0

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["fields"] == []
    assert record["pages"][0]["registration"] is not None
    candidates = record["pii_candidates"]
    assert candidates
    assert all(len(item["box_ref"]) == 4 for item in candidates)

    queue = [
        json.loads(line)
        for line in (out / "pii_queue.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert queue
    assert all(len(item["box_ref"]) == 4 for item in queue)

    assert (
        cli_main(
            [
                "pii",
                "--config",
                str(config),
                "--queue",
                str(out / "pii_queue.jsonl"),
                "--accept",
                "all",
            ]
        )
        == 0
    )
    updated = load_config(config)
    accepted = [field for field in updated.fields if field.source == "auto_pii"]
    assert accepted
    assert all(len(field.box) == 4 for field in accepted)
