"""Aggregation of stage reports and the ``formmask eval`` command."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from formmask_cli import main as cli_main
from formmask_pipeline import (
    aggregate_manifests,
    aggregate_stage_reports,
    load_page_labels,
    score_fields,
    score_labels,
    score_page_types,
)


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
                "warnings": [],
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


def test_score_page_types_reports_accuracy_and_mismatches(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 2,
                "fields": [],
                "pages": [
                    {"page": 1, "page_type": "summary"},
                    {"page": 2, "page_type": "summary"},
                ],
            },
            {
                "input": "c.pdf",
                "status": "done",
                "page_count": 1,
                "fields": [],
                "pages": [{"page": 1, "page_type": "detail"}],
            },
        ],
    )
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(
        json.dumps(
            {
                "a.pdf": {"1": "summary", "2": "transactions"},
                "b.pdf": {"1": "summary"},
            }
        ),
        encoding="utf-8",
    )
    labels = load_page_labels(labels_path)

    score = score_page_types([run / "manifest.jsonl"], labels)

    assert score["documents"] == 1
    assert score["expected_pages"] == 2
    assert score["correct_pages"] == 1
    assert score["accuracy"] == 0.5
    assert score["by_type"]["summary"] == {
        "expected": 1,
        "correct": 1,
        "recall": 1.0,
    }
    assert score["by_type"]["transactions"] == {
        "expected": 1,
        "correct": 0,
        "recall": 0.0,
    }
    assert score["mismatches"] == [
        {
            "input": "a.pdf",
            "page": 2,
            "expected": "transactions",
            "actual": "summary",
        }
    ]
    assert score["missing_documents"] == ["b.pdf"]
    assert score["unlabeled_documents"] == ["c.pdf"]


def test_load_page_labels_rejects_invalid_shapes(tmp_path: Path) -> None:
    path = tmp_path / "labels.json"
    path.write_text('{"a.pdf": ["summary"]}', encoding="utf-8")
    try:
        load_page_labels(path)
    except ValueError as exc:
        assert "must be an object" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")

    path.write_text('{"a.pdf": {"0": "summary"}}', encoding="utf-8")
    try:
        load_page_labels(path)
    except ValueError as exc:
        assert "must be >= 1" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_eval_scores_labels_and_gates_accuracy(tmp_path: Path, capsys) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 2,
                "fields": [],
                "pages": [
                    {"page": 1, "page_type": "summary"},
                    {"page": 2, "page_type": "summary"},
                ],
            }
        ],
    )
    labels = tmp_path / "labels.json"
    labels.write_text(
        json.dumps({"a.pdf": {"1": "summary", "2": "transactions"}}),
        encoding="utf-8",
    )

    assert cli_main(["eval", str(run), "--labels", str(labels)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["labels"]["accuracy"] == 0.5

    assert cli_main(["eval", str(run), "--labels", str(labels), "--require-ok"]) == 1
    assert (
        cli_main(
            ["eval", str(run), "--labels", str(labels), "--min-accuracy", "0.4"]
        )
        == 0
    )
    assert (
        cli_main(
            ["eval", str(run), "--labels", str(labels), "--min-accuracy", "0.9"]
        )
        == 1
    )


def test_eval_labels_require_manifests(tmp_path: Path, capsys) -> None:
    labels = tmp_path / "labels.json"
    labels.write_text('{"a.pdf": {"1": "summary"}}', encoding="utf-8")
    reports = tmp_path / "reports"
    reports.mkdir()
    _report(reports, "inspect_report.json", "inspect")

    assert cli_main(["eval", str(reports), "--labels", str(labels)]) == 2
    assert "--labels requires manifest.jsonl" in capsys.readouterr().err


def test_score_fields_matches_boxes_and_reports_gaps(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 1,
                "fields": [
                    {"name": "name", "page": 1, "box_ref": [10, 10, 60, 30]},
                    {"name": "date", "page": 1, "box_ref": [0, 0, 10, 10]},
                    {"name": "unexpected", "page": 1, "box_ref": [0, 0, 10, 10]},
                ],
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "fields": [
                            {"name": "name", "page": 1, "box_ref": [10, 10, 60, 30]},
                            {"name": "date", "page": 1, "box_ref": [0, 0, 10, 10]},
                            {
                                "name": "unexpected",
                                "page": 1,
                                "box_ref": [0, 0, 10, 10],
                            },
                        ],
                    }
                ],
            }
        ],
    )
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(
        json.dumps(
            {
                "a.pdf": {
                    "1": {
                        "page_type": "summary",
                        "fields": [
                            {"name": "name", "box": [10, 10, 60, 30]},
                            {"name": "date", "box": [100, 100, 150, 120]},
                            "missing",
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    labels = load_page_labels(labels_path)

    summary = score_labels([run / "manifest.jsonl"], labels)

    assert summary["accuracy"] == 1.0
    fields = summary["fields"]
    assert fields["labeled_pages"] == 1
    assert fields["expected_fields"] == 3
    assert fields["found_fields"] == 2
    assert fields["correct_fields"] == 1
    assert fields["accuracy"] == pytest.approx(1 / 3, abs=1e-6)
    assert fields["missing_fields"] == [
        {"input": "a.pdf", "page": 1, "name": "missing"}
    ]
    assert fields["unexpected_fields"] == [
        {"input": "a.pdf", "page": 1, "name": "unexpected"}
    ]
    assert fields["boxes"]["checked"] == 2
    assert fields["boxes"]["matched"] == 1
    assert fields["boxes"]["mean_iou"] == 0.5
    assert len(fields["boxes"]["mismatches"]) == 1
    mismatch = fields["boxes"]["mismatches"][0]
    assert mismatch["name"] == "date"
    assert mismatch["iou"] == 0.0


def test_score_fields_uses_input_frame_and_partial_sets(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 1,
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "fields": [
                            {
                                "name": "name",
                                "page": 1,
                                "box_ref": [1, 1, 2, 2],
                                "box_source": [5, 5, 25, 15],
                            },
                            {"name": "extra", "page": 1},
                        ],
                    }
                ],
            }
        ],
    )
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(
        json.dumps(
            {
                "a.pdf": {
                    "1": {
                        "fields": [
                            {
                                "name": "name",
                                "box": [5, 5, 25, 15],
                                "frame": "input",
                            }
                        ],
                        "fields_complete": False,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    fields = score_fields([run / "manifest.jsonl"], load_page_labels(labels_path))

    assert fields["expected_fields"] == 1
    assert fields["found_fields"] == 1
    assert fields["correct_fields"] == 1
    assert fields["accuracy"] == 1.0
    assert fields["unexpected_fields"] == []
    assert fields["boxes"]["mean_iou"] == 1.0
    assert fields["boxes"]["mismatches"] == []


@pytest.mark.parametrize(
    ("page", "message"),
    [
        ({"fields": [{"name": "a", "bogus": 1}]}, "unknown keys"),
        ({"fields": [{"name": "a", "box": [1, 2, 3]}]}, "4-number box"),
        ({"fields": [{"name": "a", "box": [10, 10, 5, 20]}]}, "x1 > x0"),
        (
            {"fields": [{"name": "a", "frame": "pixels"}]},
            "unknown frame",
        ),
        ({"fields": ["a", "a"]}, "repeats fields"),
        ({}, "needs page_type or fields"),
        ({"page_type": "summary", "fields_complete": "yes"}, "must be a boolean"),
    ],
)
def test_load_page_labels_rejects_invalid_field_labels(
    tmp_path: Path,
    page: dict,
    message: str,
) -> None:
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"a.pdf": {"1": page}}), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_page_labels(path)


def test_eval_gates_field_accuracy(tmp_path: Path, capsys) -> None:
    run = tmp_path / "run"
    run.mkdir()
    _manifest(
        run,
        [
            {
                "input": "a.pdf",
                "status": "done",
                "page_count": 1,
                "pages": [
                    {
                        "page": 1,
                        "page_type": "summary",
                        "fields": [
                            {"name": "name", "page": 1, "box_ref": [10, 10, 60, 30]},
                            {"name": "extra", "page": 1},
                        ],
                    }
                ],
            }
        ],
    )
    labels = tmp_path / "labels.json"
    labels.write_text(
        json.dumps(
            {
                "a.pdf": {
                    "1": {
                        "fields": [
                            {"name": "name", "box": [10, 10, 60, 30]},
                            "missing",
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    assert cli_main(["eval", str(run), "--labels", str(labels)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["labels"]["fields"]["accuracy"] == 0.5

    assert cli_main(["eval", str(run), "--labels", str(labels), "--require-ok"]) == 1
    assert (
        cli_main(
            ["eval", str(run), "--labels", str(labels), "--min-field-accuracy", "0.4"]
        )
        == 0
    )
    assert (
        cli_main(
            ["eval", str(run), "--labels", str(labels), "--min-field-accuracy", "0.6"]
        )
        == 1
    )
    assert (
        cli_main(["eval", str(run), "--min-field-accuracy", "0.6"]) == 1
    )

    partial = tmp_path / "partial.json"
    partial.write_text(
        json.dumps(
            {
                "a.pdf": {
                    "1": {
                        "fields": [
                            {"name": "name", "box": [10, 10, 60, 30]},
                        ],
                        "fields_complete": False,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["eval", str(run), "--labels", str(partial), "--require-ok"]) == 0
