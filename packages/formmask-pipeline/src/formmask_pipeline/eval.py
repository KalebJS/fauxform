"""Evaluation harness for per-stage efficacy review."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


def _metric_stats(values: list[dict[str, Any]]) -> dict[str, dict[str, float | int]]:
    """Summarize numeric stage metrics across reports."""
    samples: dict[str, list[float]] = defaultdict(list)
    for metrics in values:
        for key, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            samples[key].append(float(value))
    stats: dict[str, dict[str, float | int]] = {}
    for key, items in sorted(samples.items()):
        stats[key] = {
            "count": len(items),
            "min": min(items),
            "max": max(items),
            "mean": round(sum(items) / len(items), 6),
            "sum": round(sum(items), 6),
        }
    return stats


def aggregate_stage_reports(paths: Iterable[Path]) -> dict[str, Any]:
    """Aggregate saved stage report JSON files by stage.

    Each report is the JSON written by ``formmask stage``. The result keeps the
    raw metric dictionaries and adds numeric summaries so a batch of reports can
    be compared without a separate analysis script.
    """
    summary: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "count": 0,
            "ok": 0,
            "elapsed_s": 0.0,
            "warnings": 0,
            "metrics": [],
        }
    )
    reports = 0
    for path in paths:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"{path}: invalid stage report: {exc}") from exc
        if not isinstance(report, dict):
            raise ValueError(f"{path}: stage report must be a JSON object")
        stage = str(report.get("stage", "unknown"))
        raw_elapsed = report.get("elapsed_s", 0.0)
        try:
            elapsed = float(raw_elapsed)
        except (TypeError, ValueError):
            raise ValueError(
                f"{path}: invalid elapsed_s {raw_elapsed!r}"
            ) from None
        metrics = report.get("metrics") or {}
        if not isinstance(metrics, dict):
            raise ValueError(f"{path}: metrics must be a JSON object")
        warnings = report.get("warnings") or []
        if not isinstance(warnings, list):
            raise ValueError(f"{path}: warnings must be a JSON array")
        entry = summary[stage]
        entry["count"] += 1
        entry["ok"] += 1 if report.get("ok") else 0
        entry["elapsed_s"] += elapsed
        entry["warnings"] += len(warnings)
        entry["metrics"].append(metrics)
        reports += 1

    stages: dict[str, dict[str, Any]] = {}
    for stage, entry in summary.items():
        count = entry["count"]
        stages[stage] = {
            **entry,
            "elapsed_s": round(entry["elapsed_s"], 6),
            "elapsed_mean_s": round(entry["elapsed_s"] / count, 6) if count else 0.0,
            "metric_stats": _metric_stats(entry["metrics"]),
        }
    return {"reports": reports, "stages": stages}
