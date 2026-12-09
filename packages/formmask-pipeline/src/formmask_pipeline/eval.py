"""Evaluation harness for per-stage efficacy review."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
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


def _number_stats(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
        "mean": round(sum(values) / len(values), 6),
    }


def _read_manifest(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"{path}: cannot read manifest: {exc}") from exc
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: invalid manifest record: {exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{number}: manifest record must be a JSON object")
        records.append(record)
    return records


def aggregate_manifests(paths: Iterable[Path]) -> dict[str, Any]:
    """Summarize run manifests: documents, pages, fields and verification.

    Unlike :func:`aggregate_stage_reports`, this reflects actual batch output.
    It is a health summary rather than a labeled accuracy score: it reports
    verification failures, field statuses and recognition routing, not
    ground-truth correctness.
    """
    documents = 0
    errors = 0
    cancelled = 0
    pages = 0
    fields_total = 0
    warnings = 0
    verify_ok = 0
    verify_failed = 0
    fields_checked = 0
    fields_failed = 0
    field_status: Counter[str] = Counter()
    recognition_methods: Counter[str] = Counter()
    page_types: Counter[str] = Counter()
    changed_outside: list[float] = []
    inlier_ratios: list[float] = []
    unmatched_pages = 0

    for path in paths:
        for record in _read_manifest(path):
            documents += 1
            if record.get("error"):
                errors += 1
            if record.get("status") == "cancelled":
                cancelled += 1
            page_rows = record.get("pages") or []
            pages += len(page_rows) if page_rows else int(record.get("page_count") or 0)

            # Manifest v2 dedupes page warnings into the top-level list, so
            # counting both would double count them.  Fall back to page
            # warnings for older or hand-written manifests.
            document_warnings = record.get("warnings")
            if isinstance(document_warnings, list):
                warnings += len(document_warnings)
            else:
                warnings += sum(
                    len(page.get("warnings") or []) for page in page_rows
                )

            verify = record.get("verify")
            if isinstance(verify, dict) and verify:
                if verify.get("ok") is False:
                    verify_failed += 1
                else:
                    verify_ok += 1
                value = verify.get("changed_outside_fields")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    changed_outside.append(float(value))
                checked = verify.get("fields_checked")
                if isinstance(checked, int) and not isinstance(checked, bool):
                    fields_checked += checked
                failed = verify.get("fields_failed")
                if isinstance(failed, int) and not isinstance(failed, bool):
                    fields_failed += failed

            # Top-level fields are the flattened compatibility view.  Derive
            # them from pages when a manifest only carries per-page rows.
            fields = record.get("fields")
            if not isinstance(fields, list) or not fields:
                fields = [
                    row
                    for page in page_rows
                    for row in (page.get("fields") or [])
                ]
            fields_total += len(fields)
            for field in fields:
                field_status[str(field.get("status") or "unknown")] += 1

            for page in page_rows:
                recognition = page.get("recognition") or {}
                recognition_methods[str(recognition.get("method") or "unknown")] += 1
                page_type = page.get("page_type")
                page_types[str(page_type or "unmatched")] += 1
                if not page_type:
                    unmatched_pages += 1
                registration = page.get("registration") or {}
                ratio = registration.get("inlier_ratio")
                if isinstance(ratio, (int, float)) and not isinstance(ratio, bool):
                    inlier_ratios.append(float(ratio))

    return {
        "documents": documents,
        "documents_with_errors": errors,
        "documents_cancelled": cancelled,
        "pages": pages,
        "fields": fields_total,
        "warnings": warnings,
        "unmatched_pages": unmatched_pages,
        "verify": {
            "ok": verify_ok,
            "failed": verify_failed,
            "pass_rate": (
                round(verify_ok / (verify_ok + verify_failed), 6)
                if verify_ok + verify_failed
                else None
            ),
            "fields_checked": fields_checked,
            "fields_failed": fields_failed,
            "changed_outside_fields": _number_stats(changed_outside),
        },
        "field_status": dict(sorted(field_status.items())),
        "recognition_methods": dict(sorted(recognition_methods.items())),
        "page_types": dict(sorted(page_types.items())),
        "registration_inlier_ratio": _number_stats(inlier_ratios),
    }

