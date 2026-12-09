"""Multi-page document orchestration built on the page-level masking engine."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from formmask_core import (
    Artifact,
    Config,
    PageMatch,
    PageTransform,
    PipelineContext,
    StageError,
    StageResult,
)
from formmask_generators import ValueCache, seed_for
from formmask_masking import (
    MaskedDocument,
    PageJob,
    PageMaskResult,
    ResolvedField,
    mask_document,
    resolve_field_box,
    verify_document,
)
from formmask_ocr import NativeTextEngine
from formmask_pages import recognize_page
from formmask_pipeline.routing import (
    fields_for_target_page,
    page_templates,
)
from formmask_preprocess import IdentityPreprocessor
from formmask_registration import Registration, register_reference_to_target

PLANNED_STAGE_ORDER = (
    "inspect",
    "preprocess",
    "ocr",
    "recognize",
    "register",
    "locate",
    "pii",
    "mask",
    "verify",
)


@dataclass
class PreparedPage:
    """Recognition, registration and field boxes for one target page."""

    page: int
    match: PageMatch
    transform: PageTransform
    status: str = "unrecognized"
    reference_page: int | None = None
    registration: Registration | None = None
    fields: list[ResolvedField] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text_excerpt: str = ""


@dataclass
class PageOutcome:
    """One page's contribution to the manifest."""

    page: int
    page_type: str | None
    match: PageMatch
    transform: PageTransform
    status: str
    reference_page: int | None = None
    registration: Registration | None = None
    fields: list[dict[str, Any]] = field(default_factory=list)
    deskew: dict[str, Any] | None = None
    text_excerpt: str = ""
    verify: dict[str, Any] = field(
        default_factory=lambda: {
            "old_removed": True,
            "changed_outside_fields": 0.0,
            "fields_checked": 0,
            "fields_failed": 0,
            "status": "not-masked",
        }
    )
    warnings: list[str] = field(default_factory=list)


@dataclass
class DocumentResult:
    record: dict[str, Any]
    stage_results: list[StageResult] = field(default_factory=list)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _registration_dict(registration: Registration | None) -> dict[str, Any] | None:
    if registration is None:
        return None
    return registration.to_dict()


def prepare_page(
    config: Config,
    reference_doc: pymupdf.Document,
    target_page: pymupdf.Page,
    page_number: int,
    config_dir: Path,
    page_type_override: str | None = None,
) -> PreparedPage:
    """Recognize, register and locate fields for one target page."""
    templates = page_templates(config)
    text = NativeTextEngine().extract(target_page).text
    if page_type_override is not None:
        if config.page_template(page_type_override) is None:
            raise StageError(f"unknown page type {page_type_override!r}")
        match = PageMatch(
            page=page_number,
            page_type=page_type_override,
            confidence=1.0,
            method="override",
            candidates=[
                {
                    "page_type": page_type_override,
                    "confidence": 1.0,
                    "method": "override",
                }
            ],
        )
    else:
        match = recognize_page(page_number, text, templates, config.recognition)

    prepared = PreparedPage(
        page=page_number,
        match=match,
        transform=IdentityPreprocessor().normalize(target_page, config.preprocess),
        warnings=list(match.warnings),
        text_excerpt=text.strip()[:240],
    )

    if match.page_type is None:
        prepared.status = "unrecognized"
        prepared.warnings.append(f"page {page_number}: page type could not be determined")
        return prepared

    template = config.page_template(match.page_type)
    if template is None:
        prepared.status = "unrecognized"
        prepared.warnings.append(
            f"page {page_number}: page type {match.page_type!r} has no reference page"
        )
        return prepared

    if template.reference_page < 1 or template.reference_page > reference_doc.page_count:
        raise StageError(
            f"page type {match.page_type!r} references page {template.reference_page}, "
            f"but the reference PDF has {reference_doc.page_count} page(s)"
        )

    prepared.reference_page = template.reference_page
    fields = fields_for_target_page(config, page_number, match.page_type)
    if not fields:
        prepared.status = "no-fields"
        return prepared

    registration = register_reference_to_target(
        reference_doc[template.reference_page - 1],
        target_page,
        config.reference_dpi,
    )
    prepared.registration = registration
    if registration.warning:
        prepared.warnings.append(registration.warning)

    resolved: list[ResolvedField] = []
    for field_config in fields:
        box, score, warning = resolve_field_box(
            field_config,
            target_page,
            config,
            registration,
            config_dir,
        )
        if warning:
            prepared.warnings.append(warning)
        if box is None:
            prepared.warnings.append(f"could not locate field {field_config.name}")
            continue
        resolved.append(
            ResolvedField(
                field=field_config,
                box=box,
                anchor_score=score,
                page_type=match.page_type,
                reference_page=template.reference_page,
            )
        )

    prepared.fields = resolved
    if not resolved:
        prepared.status = "no-located-fields"
    else:
        prepared.status = "ready"
    return prepared


class DocumentPipeline:
    """Run recognition, per-page registration, masking and verification."""

    def __init__(self, context: PipelineContext) -> None:
        self.context = context

    @property
    def planned_stages(self) -> tuple[str, ...]:
        return PLANNED_STAGE_ORDER

    def run(self) -> DocumentResult:
        context = self.context
        config = context.config
        if config is None:
            raise StageError("DocumentPipeline requires a config")
        if not context.input_path.exists():
            raise StageError(f"input not found: {context.input_path}")

        started = time.perf_counter()
        config_dir = context.config_dir or Path(".")
        context.out_dir.mkdir(parents=True, exist_ok=True)
        output_path = context.out_dir / f"{context.input_path.stem}.masked.pdf"
        sha_in = hashlib.sha256(context.input_path.read_bytes()).hexdigest()

        prepared_pages: list[PreparedPage] = []
        reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
        try:
            input_doc = pymupdf.open(str(context.input_path))
            try:
                page_count = input_doc.page_count
                for index in range(page_count):
                    page = input_doc[index]
                    prepared_pages.append(
                        prepare_page(
                            config,
                            reference_doc,
                            page,
                            index + 1,
                            config_dir,
                        )
                    )
            finally:
                input_doc.close()
        finally:
            reference_doc.close()

        cache = ValueCache(seed_for(config.name, context.input_path.name, context.seed))
        jobs = [
            PageJob(
                page_index=page.page - 1,
                fields=page.fields,
                registration=page.registration,
                page_type=page.match.page_type,
                reference_page=page.reference_page,
            )
            for page in prepared_pages
            if page.status == "ready" and page.registration is not None
        ]

        masked = mask_document(
            context.input_path,
            output_path,
            config,
            jobs,
            cache,
        )
        report = verify_document(
            context.input_path,
            output_path,
            masked,
            page_count,
        )

        outcomes: list[PageOutcome] = []
        for prepared in prepared_pages:
            page_result = masked.page_results.get(prepared.page - 1)
            fields: list[dict[str, Any]] = []
            deskew = None
            status = prepared.status
            warnings = list(prepared.warnings)
            if page_result is not None:
                fields = page_result.fields
                deskew = page_result.deskew
                warnings.extend(page_result.warnings)
                status = "masked"
            outcomes.append(
                PageOutcome(
                    page=prepared.page,
                    page_type=prepared.match.page_type,
                    match=prepared.match,
                    transform=prepared.transform,
                    status=status,
                    reference_page=prepared.reference_page,
                    registration=prepared.registration,
                    fields=fields,
                    deskew=deskew,
                    text_excerpt=prepared.text_excerpt,
                    verify=report.pages.get(
                        prepared.page,
                        {
                            "old_removed": True,
                            "changed_outside_fields": 0.0,
                            "fields_checked": 0,
                            "fields_failed": 0,
                            "status": "not-masked",
                        },
                    ),
                    warnings=_dedupe(warnings),
                )
            )

        sha_out = hashlib.sha256(output_path.read_bytes()).hexdigest()
        page_records = [self._page_record(outcome) for outcome in outcomes]
        all_fields = [row for outcome in outcomes for row in outcome.fields]
        all_deskew = [outcome.deskew for outcome in outcomes if outcome.deskew is not None]
        first_registration = next(
            (outcome.registration for outcome in outcomes if outcome.registration is not None),
            None,
        )
        warnings = _dedupe(
            [warning for outcome in outcomes for warning in outcome.warnings]
            + list(report.warnings)
        )

        record: dict[str, Any] = {
            "manifest_version": 2,
            "input": context.input_path.name,
            "input_path": str(context.input_path.resolve()),
            "output": output_path.name,
            "seed": context.seed,
            "page_count": page_count,
            "sha256_in": sha_in,
            "sha256_out": sha_out,
            "pages": page_records,
            "registration": _registration_dict(first_registration)
            or {
                "inliers": 0.0,
                "inlier_count": 0,
                "inlier_ratio": 0.0,
                "scale": 1.0,
                "angle_deg": 0.0,
                "method": "none",
                "warning": None,
            },
            "deskew": all_deskew,
            "fields": all_fields,
            "verify": report.summary,
            "warnings": warnings,
            "elapsed_s": round(time.perf_counter() - started, 2),
        }

        stage_results = self._stage_results(outcomes, page_count)
        return DocumentResult(record=record, stage_results=stage_results)

    def _page_record(self, outcome: PageOutcome) -> dict[str, Any]:
        return {
            "page": outcome.page,
            "page_type": outcome.page_type,
            "status": outcome.status,
            "recognition": outcome.match.to_dict(),
            "preprocess": outcome.transform.to_dict(),
            "reference_page": outcome.reference_page,
            "registration": _registration_dict(outcome.registration),
            "deskew": outcome.deskew,
            "fields": outcome.fields,
            "verify": outcome.verify,
            "warnings": outcome.warnings,
        }

    def _stage_results(
        self,
        outcomes: list[PageOutcome],
        page_count: int,
    ) -> list[StageResult]:
        inspect = StageResult(
            stage="inspect",
            ok=True,
            data={
                "page_count": page_count,
                "pages": [
                    {
                        "page": outcome.page,
                        "page_type": outcome.page_type,
                        "text_excerpt": outcome.text_excerpt,
                    }
                    for outcome in outcomes
                ],
            },
            metrics={"page_count": page_count, "pages_inspected": len(outcomes)},
        )
        results = [inspect]
        for outcome in outcomes:
            results.append(
                StageResult(
                    stage="preprocess",
                    ok=True,
                    data={
                        "page": outcome.page,
                        "transform": outcome.transform.to_dict(),
                    },
                    metrics={"identity": outcome.transform.is_identity},
                )
            )
            results.append(
                StageResult(
                    stage="recognize",
                    ok=True,
                    data=outcome.match.to_dict(),
                    metrics={
                        "page_type": outcome.page_type,
                        "confidence": outcome.match.confidence,
                        "method": outcome.match.method,
                    },
                    warnings=list(outcome.match.warnings),
                )
            )
            if outcome.registration is not None:
                results.append(
                    StageResult(
                        stage="register",
                        ok=True,
                        data={
                            "page": outcome.page,
                            "page_type": outcome.page_type,
                            "reference_page": outcome.reference_page,
                            **(_registration_dict(outcome.registration) or {}),
                        },
                        metrics={
                            "inliers": outcome.registration.inliers,
                            "inlier_ratio": outcome.registration.inlier_ratio,
                            "scale": outcome.registration.scale,
                            "angle_deg": outcome.registration.angle_deg,
                            "method": outcome.registration.method,
                        },
                        warnings=[outcome.registration.warning]
                        if outcome.registration.warning
                        else [],
                    )
                )
            if outcome.fields:
                results.append(
                    StageResult(
                        stage="locate",
                        ok=True,
                        data={
                            "page": outcome.page,
                            "page_type": outcome.page_type,
                            "fields": [
                                {
                                    "name": row["name"],
                                    "page_type": row.get("page_type"),
                                    "box": row["box_target"],
                                    "anchor_score": row.get("anchor_score"),
                                }
                                for row in outcome.fields
                            ],
                        },
                        metrics={
                            "field_count": len(outcome.fields),
                            "resolved": len(outcome.fields),
                        },
                    )
                )
                results.append(
                    StageResult(
                        stage="mask",
                        ok=True,
                        data={
                            "page": outcome.page,
                            "page_type": outcome.page_type,
                            "fields": outcome.fields,
                            "deskew": outcome.deskew,
                        },
                        metrics={
                            "field_count": len(outcome.fields),
                            "statuses": _status_counts(outcome.fields),
                            "raster": bool(outcome.deskew),
                        },
                        warnings=list(outcome.warnings),
                    )
                )
            results.append(
                StageResult(
                    stage="verify",
                    ok=bool(outcome.verify.get("old_removed", True)),
                    data={"page": outcome.page, **outcome.verify},
                    metrics={
                        "old_removed": outcome.verify.get("old_removed"),
                        "changed_outside_fields": outcome.verify.get(
                            "changed_outside_fields"
                        ),
                    },
                )
            )
        return results


def _status_counts(fields: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in fields:
        status = str(row.get("status", "unknown"))
        counts[status] = counts.get(status, 0) + 1
    return counts


def mask_page_stage(context: PipelineContext, page_type: str | None = None) -> StageResult:
    """Mask one page and write a document with only that page changed."""
    config = context.config
    if config is None:
        raise StageError("stage mask requires a config")
    page_number = context.resolve_page(1)
    config_dir = context.config_dir or Path(".")
    context.out_dir.mkdir(parents=True, exist_ok=True)

    reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
    try:
        input_doc = pymupdf.open(str(context.input_path))
        try:
            input_page_count = input_doc.page_count
            if page_number < 1 or page_number > input_page_count:
                raise StageError(
                    f"page {page_number} is outside the input page count {input_page_count}"
                )
            prepared = prepare_page(
                config,
                reference_doc,
                input_doc[page_number - 1],
                page_number,
                config_dir,
                page_type_override=page_type,
            )
        finally:
            input_doc.close()
    finally:
        reference_doc.close()

    if prepared.status == "unrecognized":
        return StageResult(
            stage="mask",
            ok=False,
            data={"page": page_number, "page_type": prepared.match.page_type},
            warnings=_dedupe(prepared.warnings),
            error="page type could not be determined",
        )
    if prepared.status in ("no-fields", "no-located-fields") or not prepared.fields:
        return StageResult(
            stage="mask",
            ok=True,
            data={
                "page": page_number,
                "page_type": prepared.match.page_type,
                "reference_page": prepared.reference_page,
                "fields": [],
            },
            metrics={"field_count": 0},
            warnings=_dedupe(prepared.warnings),
        )

    if prepared.registration is None:
        raise StageError(f"page {page_number} has fields but no registration")

    output_path = context.out_dir / f"{context.input_path.stem}.page{page_number}.masked.pdf"
    cache = ValueCache(seed_for(config.name, context.input_path.name, context.seed))
    masked = mask_document(
        context.input_path,
        output_path,
        config,
        [
            PageJob(
                page_index=page_number - 1,
                fields=prepared.fields,
                registration=prepared.registration,
                page_type=prepared.match.page_type,
                reference_page=prepared.reference_page,
            )
        ],
        cache,
    )
    report = verify_document(
        context.input_path,
        output_path,
        masked,
        input_page_count,
        page_numbers=[page_number],
    )
    verify = report.pages.get(page_number, {})
    warnings = _dedupe(
        prepared.warnings + list(masked.warnings) + list(report.warnings)
    )
    ok = bool(verify.get("old_removed", True)) and bool(report.summary.get("old_removed", True))
    return StageResult(
        stage="mask",
        ok=ok,
        data={
            "page": page_number,
            "page_type": prepared.match.page_type,
            "reference_page": prepared.reference_page,
            "registration": _registration_dict(prepared.registration),
            "fields": masked.fields,
            "deskew": masked.deskew,
            "verify": verify,
            "output": str(output_path),
        },
        metrics={
            "field_count": len(masked.fields),
            "statuses": _status_counts(masked.fields),
            "old_removed": report.summary.get("old_removed"),
            "changed_outside_fields": report.summary.get("changed_outside_fields"),
        },
        warnings=warnings,
        artifacts=[
            Artifact(
                name=output_path.name,
                path=output_path,
                media_type="application/pdf",
            )
        ],
        error=None if ok else "old text remains in the masked output",
    )


def _read_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise StageError(f"manifest not found: {path}")
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _masked_from_record(record: dict[str, Any]) -> tuple[MaskedDocument, int]:
    masked = MaskedDocument()
    page_records = record.get("pages")
    if isinstance(page_records, list):
        for page_record in page_records:
            page_number = int(page_record.get("page", 0))
            if page_number < 1:
                continue
            page_result = PageMaskResult(
                page=page_number,
                page_type=page_record.get("page_type"),
                reference_page=page_record.get("reference_page"),
                fields=list(page_record.get("fields", [])),
                deskew=page_record.get("deskew"),
            )
            masked.page_results[page_number - 1] = page_result
            masked.fields.extend(page_result.fields)
            if page_result.deskew is not None:
                masked.deskew.append(page_result.deskew)
        page_count = int(
            record.get("page_count")
            or (len(page_records) if page_records is not None else 0)
        )
        return masked, page_count

    # v1 record support: page is an integer count and fields are flat.
    fields = list(record.get("fields", []))
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in fields:
        grouped.setdefault(int(row.get("page", 1)), []).append(row)
    for page_number, rows in grouped.items():
        page_result = PageMaskResult(page=page_number, fields=rows)
        masked.page_results[page_number - 1] = page_result
        masked.fields.extend(rows)
    deskew_by_page = {
        int(item.get("page", 0)): item
        for item in record.get("deskew", [])
        if isinstance(item, dict)
    }
    for page_number, item in deskew_by_page.items():
        if page_number - 1 in masked.page_results:
            masked.page_results[page_number - 1].deskew = item
            masked.deskew.append(item)
    page_count = int(record.get("pages") or len(grouped) or 0)
    return masked, page_count


def verify_stage(
    context: PipelineContext,
    output_path: Path | None = None,
    manifest_path: Path | None = None,
    page_numbers: list[int] | None = None,
) -> StageResult:
    """Verify a previously written run's output against its manifest."""
    manifest_path = manifest_path or (context.out_dir / "manifest.jsonl")
    records = _read_manifest(manifest_path)
    input_name = context.input_path.name
    input_abs = str(context.input_path.resolve())
    matches = [
        record
        for record in records
        if record.get("input") == input_name
        or record.get("input_path") == input_abs
        or (
            record.get("input_path")
            and Path(str(record["input_path"])).resolve() == context.input_path.resolve()
        )
    ]
    if not matches:
        return StageResult(
            stage="verify",
            ok=False,
            error=f"no manifest record for {context.input_path.name} in {manifest_path}",
        )

    requested = page_numbers
    if requested is None and context.page is not None:
        requested = [context.page]

    outputs: list[dict[str, Any]] = []
    all_pages: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []
    ok = True
    for record in matches:
        if not record.get("output") or record.get("status") == "error":
            ok = False
            warnings.append(f"manifest record has no masked output: {record.get('input')}")
            continue
        masked, page_count = _masked_from_record(record)
        record_output = Path(str(record["output"]))
        candidate = output_path or (context.out_dir / record_output)
        if not candidate.exists():
            ok = False
            warnings.append(f"masked output not found: {candidate}")
            outputs.append(
                {
                    "input": record.get("input"),
                    "output": str(candidate),
                    "ok": False,
                }
            )
            continue
        report = verify_document(
            context.input_path,
            candidate,
            masked,
            page_count,
            page_numbers=requested,
        )
        all_pages.update(report.pages)
        warnings.extend(report.warnings)
        record_ok = bool(report.summary.get("old_removed", True))
        ok = ok and record_ok
        outputs.append(
            {
                "input": record.get("input"),
                "output": str(candidate),
                "ok": record_ok,
                "verify": report.summary,
            }
        )

    changed_values = [
        page.get("changed_outside_fields", 0.0) for page in all_pages.values()
    ]
    return StageResult(
        stage="verify",
        ok=ok,
        data={
            "outputs": outputs,
            "pages": all_pages,
            "old_removed": all(
                page.get("old_removed", True) for page in all_pages.values()
            ),
            "changed_outside_fields": max(changed_values) if changed_values else 0.0,
        },
        metrics={
            "records": len(matches),
            "pages_checked": len(all_pages),
            "changed_outside_fields": max(changed_values) if changed_values else 0.0,
        },
        warnings=_dedupe(warnings),
    )
