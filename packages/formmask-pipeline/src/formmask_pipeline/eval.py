"""Evaluation harness scaffolding for per-stage efficacy review."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


def aggregate_stage_reports(paths: Iterable[Path]) -> dict[str, Any]:
    """Aggregate saved stage report JSON files by stage.

    This is intentionally a thin scaffold: it proves the report format is
    reviewable before stage-specific benchmarks and labeled ground truth land.
    """
    summary: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "ok": 0, "elapsed_s": 0.0, "metrics": []}
    )
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        stage = str(report.get("stage", "unknown"))
        entry = summary[stage]
        entry["count"] += 1
        entry["ok"] += 1 if report.get("ok") else 0
        entry["elapsed_s"] += float(report.get("elapsed_s", 0.0))
        entry["metrics"].append(report.get("metrics", {}))
    return {"stages": dict(summary)}


def evaluate_stage(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Reserved entry point for labeled stage benchmarks."""
    raise NotImplementedError(
        "labeled stage benchmarks are planned; use aggregate_stage_reports for now"
    )
