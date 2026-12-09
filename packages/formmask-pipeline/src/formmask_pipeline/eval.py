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
            warnings += len(record.get("warnings") or [])
            page_rows = record.get("pages") or []
            pages += len(page_rows) if page_rows else int(record.get("page_count") or 0)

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
                if isinstance(checked, int):
                    fields_checked += checked
                failed = verify.get("fields_failed")
                if isinstance(failed, int):
                    fields_failed += failed

            fields = record.get("fields") or []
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
                warnings += len(page.get("warnings") or [])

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


def load_page_labels(path: Path) -> dict[str, dict[int, str]]:
    """Load a page-type label file.

    Shape::

        {"form.pdf": {"1": "summary", "2": "transactions"}}

    Keys may be manifest ``input`` names or ``input_path`` values.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid labels file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: labels must be a JSON object")
    labels: dict[str, dict[int, str]] = {}
    for document, pages in raw.items():
        if not isinstance(pages, dict):
            raise ValueError(f"{path}: labels for {document!r} must be an object")
        parsed: dict[int, str] = {}
        for page, page_type in pages.items():
            try:
                page_number = int(page)
            except (TypeError, ValueError):
                raise ValueError(
                    f"{path}: page key {page!r} for {document!r} is not an integer"
                ) from None
            if page_number < 1:
                raise ValueError(
                    f"{path}: page key {page!r} for {document!r} must be >= 1"
                )
            if not str(page_type).strip():
                raise ValueError(
                    f"{path}: page {page_number} for {document!r} has no page type"
                )
            parsed[page_number] = str(page_type)
        labels[str(document)] = parsed
    return labels


def score_page_types(
    paths: Iterable[Path],
    labels: dict[str, dict[int, str]],
) -> dict[str, Any]:
    """Compare manifest recognition against labeled page types."""
    expected = 0
    correct = 0
    mismatches: list[dict[str, Any]] = []
    missing_documents: list[str] = []
    unlabeled_documents: list[str] = []
    by_type: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()

    for path in paths:
        for record in _read_manifest(path):
            input_name = str(record.get("input") or "")
            input_path = str(record.get("input_path") or "")
            key = next(
                (candidate for candidate in (input_name, input_path) if candidate in labels),
                None,
            )
            if key is None:
                unlabeled_documents.append(input_name or input_path)
                continue
            seen.add(key)
            pages = {
                int(page["page"]): page
                for page in record.get("pages") or []
                if page.get("page") is not None
            }
            for page_number, expected_type in labels[key].items():
                expected += 1
                actual_type = pages.get(page_number, {}).get("page_type")
                bucket = by_type.setdefault(
                    expected_type,
                    {"expected": 0, "correct": 0},
                )
                bucket["expected"] += 1
                if actual_type == expected_type:
                    correct += 1
                    bucket["correct"] += 1
                else:
                    mismatches.append(
                        {
                            "input": input_name,
                            "page": page_number,
                            "expected": expected_type,
                            "actual": actual_type,
                        }
                    )

    for key in labels:
        if key not in seen:
            missing_documents.append(key)
    for bucket in by_type.values():
        bucket["recall"] = (
            round(bucket["correct"] / bucket["expected"], 6)
            if bucket["expected"]
            else None
        )
    return {
        "documents": len(seen),
        "expected_pages": expected,
        "correct_pages": correct,
        "accuracy": round(correct / expected, 6) if expected else None,
        "by_type": dict(sorted(by_type.items())),
        "mismatches": mismatches,
        "missing_documents": missing_documents,
        "unlabeled_documents": unlabeled_documents,
    }
