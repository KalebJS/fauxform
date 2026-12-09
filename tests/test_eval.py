"""Aggregation of stage reports and the ``formmask eval`` command."""

from __future__ import annotations

import json
from pathlib import Path

from formmask_cli import main as cli_main
from formmask_pipeline import aggregate_stage_reports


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
    assert "no *_report.json" in capsys.readouterr().err

    bad = tmp_path / "bad_report.json"
    bad.write_text("{not json", encoding="utf-8")
    assert cli_main(["eval", str(bad)]) == 2
    assert "invalid stage report" in capsys.readouterr().err
