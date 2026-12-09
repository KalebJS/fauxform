"""Evaluation harness for per-stage efficacy review."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

_FIELD_FRAMES = {
    "reference": "box_ref",
    "input": "box_source",
    "target": "box_target",
}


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


@dataclass(frozen=True)
class FieldLabel:
    """Expected field on a labeled page.

    ``box`` is optional and uses ``[x0, y0, x1, y1]`` in the frame named by
    ``frame`` (``reference``, ``input`` or ``target``). The default reference
    frame matches config field boxes.
    """

    name: str
    box: tuple[float, float, float, float] | None = None
    frame: str = "reference"


@dataclass(frozen=True)
class PageLabel:
    """Expected page type and/or field set for one page."""

    page_type: str | None = None
    fields: tuple[FieldLabel, ...] = ()
    fields_complete: bool = True


def _parse_label_box(
    path: Path,
    document: str,
    page: int,
    name: str,
    value: Any,
) -> tuple[float, float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError(
            f"{path}: field {name!r} on page {page} of {document!r} needs "
            "a 4-number box"
        )
    numbers: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(
                f"{path}: field {name!r} on page {page} of {document!r} has "
                f"a non-numeric box value {item!r}"
            )
        number = float(item)
        if not math.isfinite(number):
            raise ValueError(
                f"{path}: field {name!r} on page {page} of {document!r} has "
                "a non-finite box value"
            )
        numbers.append(number)
    if numbers[2] <= numbers[0] or numbers[3] <= numbers[1]:
        raise ValueError(
            f"{path}: field {name!r} on page {page} of {document!r} needs "
            "[x0, y0, x1, y1] with x1 > x0 and y1 > y0"
        )
    return (numbers[0], numbers[1], numbers[2], numbers[3])


def _parse_field_label(
    path: Path,
    document: str,
    page: int,
    value: Any,
) -> FieldLabel:
    if isinstance(value, str):
        name = value.strip()
        if not name:
            raise ValueError(
                f"{path}: page {page} of {document!r} has an empty field name"
            )
        return FieldLabel(name=name)
    if not isinstance(value, dict):
        raise ValueError(
            f"{path}: fields on page {page} of {document!r} must be names or objects"
        )
    unknown = set(value) - {"name", "box", "frame"}
    if unknown:
        raise ValueError(
            f"{path}: field on page {page} of {document!r} has unknown keys "
            f"{sorted(unknown)}"
        )
    raw_name = value.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        raise ValueError(
            f"{path}: field on page {page} of {document!r} needs a non-empty name"
        )
    frame = value.get("frame", "reference")
    if frame not in _FIELD_FRAMES:
        raise ValueError(
            f"{path}: field {raw_name!r} on page {page} of {document!r} has "
            f"unknown frame {frame!r}; expected one of {sorted(_FIELD_FRAMES)}"
        )
    box = None
    if value.get("box") is not None:
        box = _parse_label_box(path, document, page, raw_name, value["box"])
    return FieldLabel(name=raw_name.strip(), box=box, frame=str(frame))


def _parse_page_label(
    path: Path,
    document: str,
    page: int,
    value: Any,
) -> PageLabel:
    if isinstance(value, str):
        if not value.strip():
            raise ValueError(
                f"{path}: page {page} of {document!r} has no page type"
            )
        return PageLabel(page_type=value)
    if not isinstance(value, dict):
        raise ValueError(
            f"{path}: page {page} of {document!r} must be a page type or object"
        )
    unknown = set(value) - {"page_type", "fields", "fields_complete"}
    if unknown:
        raise ValueError(
            f"{path}: page {page} of {document!r} has unknown keys {sorted(unknown)}"
        )
    page_type = value.get("page_type")
    if page_type is not None and (
        not isinstance(page_type, str) or not page_type.strip()
    ):
        raise ValueError(
            f"{path}: page {page} of {document!r} has an invalid page_type"
        )
    raw_fields = value.get("fields", [])
    if not isinstance(raw_fields, list):
        raise ValueError(
            f"{path}: fields on page {page} of {document!r} must be a list"
        )
    fields = tuple(
        _parse_field_label(path, document, page, item) for item in raw_fields
    )
    names = [field.name for field in fields]
    duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
    if duplicates:
        raise ValueError(
            f"{path}: page {page} of {document!r} repeats fields {duplicates}"
        )
    complete = value.get("fields_complete", True)
    if not isinstance(complete, bool):
        raise ValueError(
            f"{path}: fields_complete on page {page} of {document!r} must be a boolean"
        )
    if page_type is None and not fields:
        raise ValueError(
            f"{path}: page {page} of {document!r} needs page_type or fields"
        )
    return PageLabel(
        page_type=page_type.strip() if isinstance(page_type, str) else None,
        fields=fields,
        fields_complete=complete,
    )


def load_page_labels(path: Path) -> dict[str, dict[int, PageLabel]]:
    """Load page-type and field ground truth.

    Shape::

        {
          "form.pdf": {
            "1": "summary",
            "2": {
              "page_type": "transactions",
              "fields": [
                "account",
                {"name": "date", "box": [60, 120, 180, 140], "frame": "reference"}
              ],
              "fields_complete": true
            }
          }
        }

    Keys may be manifest ``input`` names or ``input_path`` values. Page and
    field boxes use ``[x0, y0, x1, y1]``; the default ``reference`` frame
    matches config field boxes. Set ``fields_complete`` to false when the
    listed fields are a subset rather than the page's full field set.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid labels file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: labels must be a JSON object")
    labels: dict[str, dict[int, PageLabel]] = {}
    for document, pages in raw.items():
        if not isinstance(pages, dict):
            raise ValueError(f"{path}: labels for {document!r} must be an object")
        parsed: dict[int, PageLabel] = {}
        for page, value in pages.items():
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
            parsed[page_number] = _parse_page_label(
                path, str(document), page_number, value
            )
        labels[str(document)] = parsed
    return labels


def _manifest_page_rows(record: dict[str, Any]) -> dict[int, dict[str, Any]]:
    pages: dict[int, dict[str, Any]] = {}
    for page in record.get("pages") or []:
        try:
            number = int(page.get("page"))
        except (TypeError, ValueError):
            continue
        pages[number] = page
    return pages


def _page_field_rows(
    record: dict[str, Any],
    pages: dict[int, dict[str, Any]],
    page_number: int,
) -> list[dict[str, Any]]:
    page = pages.get(page_number)
    if page is not None and isinstance(page.get("fields"), list):
        return list(page["fields"])
    rows: list[dict[str, Any]] = []
    for row in record.get("fields") or []:
        try:
            row_page = int(row.get("page"))
        except (TypeError, ValueError):
            continue
        if row_page == page_number:
            rows.append(row)
    return rows


def _label_key(
    record: dict[str, Any],
    labels: dict[str, dict[int, Any]],
) -> str | None:
    input_name = str(record.get("input") or "")
    input_path = str(record.get("input_path") or "")
    return next(
        (candidate for candidate in (input_name, input_path) if candidate in labels),
        None,
    )


def score_page_types(
    paths: Iterable[Path],
    labels: dict[str, dict[int, PageLabel]],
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
            key = _label_key(record, labels)
            if key is None:
                unlabeled_documents.append(input_name or str(record.get("input_path") or ""))
                continue
            seen.add(key)
            pages = _manifest_page_rows(record)
            for page_number, page_label in labels[key].items():
                expected_type = page_label.page_type
                if expected_type is None:
                    continue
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


def _box_iou(
    expected: tuple[float, float, float, float],
    actual: Any,
) -> float | None:
    if not isinstance(actual, (list, tuple)) or len(actual) != 4:
        return None
    try:
        values = [float(value) for value in actual]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in values):
        return None
    ax0, ay0, ax1, ay1 = (
        min(values[0], values[2]),
        min(values[1], values[3]),
        max(values[0], values[2]),
        max(values[1], values[3]),
    )
    ex0, ey0, ex1, ey1 = expected
    ix0 = max(ex0, ax0)
    iy0 = max(ey0, ay0)
    ix1 = min(ex1, ax1)
    iy1 = min(ey1, ay1)
    intersection = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    expected_area = (ex1 - ex0) * (ey1 - ey0)
    actual_area = (ax1 - ax0) * (ay1 - ay0)
    union = expected_area + actual_area - intersection
    if union <= 0:
        return None
    return intersection / union


def score_fields(
    paths: Iterable[Path],
    labels: dict[str, dict[int, PageLabel]],
    *,
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    """Compare manifest field rows against labeled fields.

    Fields are matched by name on the labeled page. A field is correct when
    it is present and, if a ground-truth box was supplied, overlaps it at or
    above ``iou_threshold``. Rows on a page whose label declares the complete
    field set but are not listed are reported as unexpected.
    """
    if not 0 < iou_threshold <= 1:
        raise ValueError("iou_threshold must be in (0, 1]")
    labeled_pages = 0
    expected = 0
    found = 0
    correct = 0
    missing_fields: list[dict[str, Any]] = []
    unexpected_fields: list[dict[str, Any]] = []
    box_mismatches: list[dict[str, Any]] = []
    box_ious: list[float] = []
    box_checked = 0
    box_matched = 0

    for path in paths:
        for record in _read_manifest(path):
            input_name = str(record.get("input") or "")
            key = _label_key(record, labels)
            if key is None:
                continue
            pages = _manifest_page_rows(record)
            for page_number, page_label in labels[key].items():
                if not page_label.fields:
                    continue
                labeled_pages += 1
                rows = _page_field_rows(record, pages, page_number)
                by_name: dict[str, list[dict[str, Any]]] = {}
                for row in rows:
                    by_name.setdefault(str(row.get("name") or ""), []).append(row)
                expected_counts = Counter(field.name for field in page_label.fields)

                for field in page_label.fields:
                    expected += 1
                    candidates = by_name.get(field.name) or []
                    row = candidates.pop(0) if candidates else None
                    if row is None:
                        missing_fields.append(
                            {
                                "input": input_name,
                                "page": page_number,
                                "name": field.name,
                            }
                        )
                        continue
                    found += 1
                    ok = True
                    if field.box is not None:
                        box_checked += 1
                        box_key = _FIELD_FRAMES[field.frame]
                        actual_box = row.get(box_key)
                        iou = _box_iou(field.box, actual_box)
                        if iou is None:
                            ok = False
                            box_mismatches.append(
                                {
                                    "input": input_name,
                                    "page": page_number,
                                    "name": field.name,
                                    "frame": field.frame,
                                    "expected": list(field.box),
                                    "actual": actual_box,
                                    "iou": None,
                                }
                            )
                        else:
                            box_ious.append(iou)
                            if iou < iou_threshold:
                                ok = False
                                box_mismatches.append(
                                    {
                                        "input": input_name,
                                        "page": page_number,
                                        "name": field.name,
                                        "frame": field.frame,
                                        "expected": list(field.box),
                                        "actual": list(actual_box),
                                        "iou": round(iou, 6),
                                    }
                                )
                            else:
                                box_matched += 1
                    if ok:
                        correct += 1

                if page_label.fields_complete:
                    actual_counts = Counter(
                        str(row.get("name") or "") for row in rows
                    )
                    for name in sorted(actual_counts):
                        extra = actual_counts[name] - expected_counts.get(name, 0)
                        for _ in range(max(extra, 0)):
                            unexpected_fields.append(
                                {
                                    "input": input_name,
                                    "page": page_number,
                                    "name": name,
                                }
                            )

    return {
        "labeled_pages": labeled_pages,
        "expected_fields": expected,
        "found_fields": found,
        "correct_fields": correct,
        "accuracy": round(correct / expected, 6) if expected else None,
        "missing_fields": missing_fields,
        "unexpected_fields": unexpected_fields,
        "boxes": {
            "checked": box_checked,
            "matched": box_matched,
            "iou_threshold": iou_threshold,
            "mean_iou": (
                round(sum(box_ious) / len(box_ious), 6) if box_ious else None
            ),
            "mismatches": box_mismatches,
        },
    }


def score_labels(
    paths: Iterable[Path],
    labels: dict[str, dict[int, PageLabel]],
    *,
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    """Score page types and fields against the same label file."""
    paths = list(paths)
    summary = score_page_types(paths, labels)
    summary["fields"] = score_fields(paths, labels, iou_threshold=iou_threshold)
    return summary
