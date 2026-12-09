"""Aggregation of stage reports and the ``formmask eval`` command."""

from __future__ import annotations

import json
from pathlib import Path

from formmask_cli import main as cli_main
from formmask_pipeline import aggregate_manifests, aggregate_stage_reports


def _report(
    directory: Path,
    name: str,
    stage: str,
    *,
    ok: bool = True,
    elapsed: float = 0.1,
    metrics: dict | None = None,
    warnings: list[str] | None = None,
) -> Path:
    path = directory / name
    path.write_text(
        json.dumps(
            {
                "stage": stage,
                "ok": ok,
                "elapsed_s": elapsed,
                "metrics": metrics or {},
                "warnings": warnings or [],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_aggregate_stage_reports_summarizes_metrics(tmp_path: Path) -> None:
    _report(
        tmp_path,
        "preprocess_a.json",
        "preprocess",
        elapsed=0.2,
        metrics={"rotation_deg": 0, "identity": True},
    )
    _report(
        tmp_path,
        "preprocess_b.json",
        "preprocess",
        ok=False,
        elapsed=0.4,
        metrics={"rotation_deg": 2, "identity": False},
        warnings=["crop disabled"],
    )
    _report(
        tmp_path,
        "recognize.json",
        "recognize",
        metrics={"confidence": 0.9, "page_type": "summary"},
    )

    summary = aggregate_stage_reports(sorted(tmp_path.glob("*.json")))
    assert summary["reports"] == 3

    preprocess = summary["stages"]["preprocess"]
    assert preprocess["count"] == 2
    assert preprocess["ok"] == 1
    assert preprocess["warnings"] == 1
    assert preprocess["elapsed_s"] == 0.6
    assert preprocess["elapsed_mean_s"] == 0.3
    stats = preprocess["metric_stats"]
    assert stats["rotation_deg"] == {
        "count": 2,
        "min": 0.0,
        "max": 2.0,
        "mean": 1.0,
        "sum": 2.0,
    }
    assert "identity" not in stats
    assert summary["stages"]["recognize"]["metric_stats"]["confidence"]["mean"] == 0.9
    assert "page_type" not in summary["stages"]["recognize"]["metric_stats"]


def test_eval_command_prints_and_writes_json(tmp_path: Path, capsys) -> None:
    reports = tmp_path / "reports"
    reports.mkdir()
    _report(reports, "inspect_report.json", "inspect", metrics={"page_count": 3})

    assert cli_main(["eval", str(reports)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stages"]["inspect"]["metric_stats"]["page_count"]["max"] == 3.0

    target = tmp_path / "summary.json"
    assert cli_main(["eval", str(reports), "--out", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8"))["reports"] == 1


def test_eval_require_ok_fails_on_a_failed_report(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    reports.mkdir()
    _report(reports, "mask_report.json", "mask", ok=False)

    assert cli_main(["eval", str(reports)]) == 0
    assert cli_main(["eval", str(reports), "--require-ok"]) == 1


def test_eval_rejects_missing_or_invalid_input(tmp_path: Path, capsys) -> None:
    assert cli_main(["eval", str(tmp_path / "missing")]) == 2
    assert "path not found" in capsys.readouterr().err

    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli_main(["eval", str(empty)]) == 2
    assert "no *_report.json or manifest.jsonl" in capsys.readouterr().err

    bad = tmp_path / "bad_report.json"
    bad.write_text("{not json", encoding="utf-8")
    assert cli_main(["eval", str(bad)]) == 2
    assert "invalid stage report" in capsys.readouterr().err


def _manifest(directory: Path, records: list[dict]) -> Path:
    path = directory / "manifest.jsonl"
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )
    return path


def test_aggregate_manifests_summarizes_runs(tmp_path: Path) -> None:
    path = _manifest(
        tmp_path,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 2,
                "fields": [
                    {"name": "name", "status": "replaced"},
                    {"name": "sig", "status": "replaced-signature"},
                ],
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "recognition": {"method": "bookmark"},
                        "registration": {"inlier_ratio": 0.98},
                        "warnings": [],
                    },
                    {
                        "page": 2,
                        "page_type": "transactions",
                        "recognition": {"method": "rule"},
                        "registration": {"inlier_ratio": 0.9},
                        "warnings": ["low contrast"],
                    },
                ],
                "verify": {
                    "ok": True,
                    "changed_outside_fields": 0.001,
                    "fields_checked": 2,
                    "fields_failed": 0,
                },
                # Manifest v2 dedupes page warnings here; eval counts this list
                # rather than the matching page row.
                "warnings": ["low contrast"],
            },
            {
                "input": "b.pdf",
                "status": "done",
                "page_count": 1,
                "fields": [{"name": "ssn", "status": "replaced-raster"}],
                "pages": [
                    {
                        "page": 1,
                        "page_type": None,
                        "recognition": {"method": "unmatched"},
                        "registration": None,
                        "warnings": [],
                    }
                ],
                "verify": {
                    "ok": False,
                    "changed_outside_fields": 0.02,
                    "fields_checked": 1,
                    "fields_failed": 1,
                },
                "warnings": ["page 1 unmatched"],
            },
            {
                "input": "c.pdf",
                "status": "error",
                "error": "StageError: boom",
                "page_count": 0,
                "fields": [],
                "pages": [],
                "warnings": [],
            },
        ],
    )

    summary = aggregate_manifests([path])

    assert summary["documents"] == 3
    assert summary["documents_with_errors"] == 1
    assert summary["pages"] == 3
    assert summary["fields"] == 3
    assert summary["unmatched_pages"] == 1
    assert summary["field_status"] == {
        "replaced": 1,
        "replaced-raster": 1,
        "replaced-signature": 1,
    }
    assert summary["recognition_methods"] == {
        "bookmark": 1,
        "rule": 1,
        "unmatched": 1,
    }
    assert summary["page_types"] == {
        "summary": 1,
        "transactions": 1,
        "unmatched": 1,
    }
    verify = summary["verify"]
    assert verify["ok"] == 1
    assert verify["failed"] == 1
    assert verify["pass_rate"] == 0.5
    assert verify["fields_checked"] == 3
    assert verify["fields_failed"] == 1
    assert verify["changed_outside_fields"]["max"] == 0.02
    assert summary["registration_inlier_ratio"]["max"] == 0.98
    assert summary["warnings"] == 2


def test_eval_accepts_a_manifest_directory(tmp_path: Path, capsys) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 1,
                "fields": [{"name": "name", "status": "replaced"}],
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "recognition": {"method": "rule"},
                    }
                ],
                "verify": {
                    "ok": True,
                    "changed_outside_fields": 0.0,
                    "fields_checked": 1,
                    "fields_failed": 0,
                },
            }
        ],
    )

    assert cli_main(["eval", str(run)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["reports"] == 0
    assert payload["manifests"]["documents"] == 1
    assert payload["manifests"]["field_status"]["replaced"] == 1
    assert cli_main(["eval", str(run), "--require-ok"]) == 0


def test_eval_require_ok_fails_on_a_failed_manifest(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 1,
                "fields": [{"name": "name", "status": "replaced-verify-failed"}],
                "pages": [{"page": 1, "page_type": "summary"}],
                "verify": {
                    "ok": False,
                    "changed_outside_fields": 0.3,
                    "fields_checked": 1,
                    "fields_failed": 1,
                },
            }
        ],
    )

    assert cli_main(["eval", str(run)]) == 0
    assert cli_main(["eval", str(run), "--require-ok"]) == 1


def test_aggregate_manifests_dedupes_api_history_and_run_copies(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    history: list[dict] = []
    for job_id in ("job1", "job2"):
        run_dir = out / job_id
        run_dir.mkdir(parents=True)
        record = {
            "run_id": job_id,
            "input": "a.pdf",
            "input_path": str(tmp_path / "a.pdf"),
            "output": "a.masked.pdf",
            "status": "done",
            "page_count": 1,
            "fields": [],
            "pages": [{"page": 1, "page_type": "summary"}],
            "verify": {"ok": True},
            "warnings": [],
        }
        _manifest(run_dir, [record])
        historical = dict(record)
        historical["output"] = f"{job_id}/a.masked.pdf"
        history.append(historical)
    _manifest(out, history)

    summary = aggregate_manifests(
        sorted(out.rglob("manifest.jsonl"))
    )

    assert summary["documents"] == 2
    assert summary["pages"] == 2


def test_aggregate_manifests_handles_v1_integer_pages(tmp_path: Path) -> None:
    path = _manifest(
        tmp_path,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "pages": 2,
                "fields": [],
                "warnings": ["low contrast"],
            }
        ],
    )

    summary = aggregate_manifests([path])

    assert summary["documents"] == 1
    assert summary["pages"] == 2


def test_aggregate_manifests_counts_unique_document_warnings(
    tmp_path: Path,
) -> None:
    path = _manifest(
        tmp_path,
        [
            {
                "input": "a.pdf",
                "pages": [
                    {"page": 1, "warnings": ["low contrast"]},
                    {"page": 2, "warnings": ["low contrast"]},
                ],
                "warnings": ["low contrast"],
            }
        ],
    )

    assert aggregate_manifests([path])["warnings"] == 1


def test_aggregate_manifests_normalizes_empty_and_malformed_labels(
    tmp_path: Path,
) -> None:
    path = _manifest(
        tmp_path,
        [
            {
                "input": "a.pdf",
                "pages": [
                    {
                        "page": 1,
                        "page_type": " summary ",
                        "recognition": {"method": "sequence"},
                    },
                    {"page": 2, "page_type": ""},
                    {"page": 3, "page_type": 123},
                    {
                        "page": 4,
                        "page_type": None,
                        "recognition": {"method": ""},
                        "registration": "not-a-dict",
                    },
                ],
                "fields": [{"status": None}, {"status": "replaced"}],
                "warnings": [],
            }
        ],
    )

    summary = aggregate_manifests([path])

    assert summary["page_types"] == {"summary": 1, "unmatched": 3}
    assert summary["unmatched_pages"] == 3
    assert summary["recognition_methods"] == {"sequence": 1, "unknown": 3}
    assert summary["field_status"] == {"replaced": 1, "unknown": 1}


def test_aggregate_stage_reports_rejects_malformed_fields(tmp_path: Path) -> None:
    base = {"stage": "inspect", "ok": True, "elapsed_s": 0.1, "metrics": {}}
    cases = [
        ({**base, "metrics": []}, "metrics must be a JSON object"),
        ({**base, "warnings": "warn"}, "warnings must be a JSON array"),
        ({**base, "elapsed_s": "soon"}, "invalid elapsed_s"),
    ]
    for index, (report, message) in enumerate(cases):
        path = tmp_path / f"report{index}.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        try:
            aggregate_stage_reports([path])
        except ValueError as exc:
            assert message in str(exc)
        else:  # pragma: no cover - the assertion above must fire
            raise AssertionError(f"expected a ValueError for {message}")


def test_eval_require_ok_fails_on_cancelled_document(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "cancelled",
                "page_count": 0,
                "fields": [],
                "pages": [],
                "warnings": ["cancelled"],
            }
        ],
    )

    assert cli_main(["eval", str(run)]) == 0
    assert cli_main(["eval", str(run), "--require-ok"]) == 1


def test_eval_rejects_a_stage_report_without_a_stage(
    tmp_path: Path, capsys
) -> None:
    report = tmp_path / "nameless_report.json"
    report.write_text(
        json.dumps({"ok": True, "elapsed_s": 0.1, "metrics": {}}),
        encoding="utf-8",
    )

    assert cli_main(["eval", str(report)]) == 2
    assert "stage report has no stage" in capsys.readouterr().err


def test_aggregate_manifests_rejects_invalid_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "manifest.jsonl"
    path.write_text('{"input": "a.pdf"}\n{not json}\n', encoding="utf-8")
    try:
        aggregate_manifests([path])
    except ValueError as exc:
        assert "invalid manifest record" in str(exc)
    else:  # pragma: no cover - the assertion above must fire
        raise AssertionError("expected a ValueError")


def test_eval_rejects_other_jsonl_files(tmp_path: Path, capsys) -> None:
    queue = tmp_path / "pii_queue.jsonl"
    queue.write_text('{"text": "alice@example.com"}\n', encoding="utf-8")

    assert cli_main(["eval", str(queue)]) == 2
    assert "expected manifest.jsonl" in capsys.readouterr().err


def test_aggregate_manifests_falls_back_to_page_rows(tmp_path: Path) -> None:
    path = _manifest(
        tmp_path,
        [
            {
                "input": "a.pdf",
                "page_count": 1,
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "fields": [{"name": "name", "status": "replaced"}],
                        "warnings": ["page warning"],
                    }
                ],
            }
        ],
    )

    summary = aggregate_manifests([path])

    assert summary["fields"] == 1
    assert summary["field_status"] == {"replaced": 1}
    assert summary["warnings"] == 1
