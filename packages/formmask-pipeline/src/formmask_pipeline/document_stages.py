"""Stage wrappers for single-page masking and run verification."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

from formmask_core import (
    Artifact,
    PageTransform,
    PipelineContext,
    StageError,
    StageResult,
)
from formmask_core.manifest import read_manifest
from formmask_generators import ValueCache, seed_for
from formmask_masking import (
    MaskedDocument,
    PageJob,
    PageMaskResult,
    mask_document,
    verify_document,
)
from formmask_pages import RecognitionOutcome, recognize_document
from formmask_pipeline.observe import (
    build_layout_scorer,
    document_bookmarks,
    observe_page,
)
from formmask_pipeline.prepare import _registration_dict, prepare_page
from formmask_pipeline.routing import page_templates
from formmask_pipeline.util import dedupe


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
    recognition: RecognitionOutcome | None = None

    reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
    try:
        input_doc = pymupdf.open(str(context.input_path))
        try:
            input_page_count = input_doc.page_count
            if page_number < 1 or page_number > input_page_count:
                raise StageError(
                    f"page {page_number} is outside the input page count {input_page_count}"
                )
            # Sequence alignment needs the whole document; page_map warnings
            # are per-document too.  Layout fallback only needs the pages it
            # may score.  Using document-level recognition keeps `stage mask`
            # consistent with `run`; calling prepare_page without it leaves
            # layout-only and sequence-dependent pages unrecognized.
            numbers = (
                list(range(1, input_page_count + 1))
                if page_type is None
                and (config.recognition.sequence or config.recognition.page_map)
                else [page_number]
            )
            bookmarks = document_bookmarks(input_doc)
            observed_pages = [
                observe_page(
                    config,
                    input_doc[number - 1],
                    number,
                    bookmark=bookmarks.get(number),
                )
                for number in numbers
            ]
            if page_type is None:
                recognition = recognize_document(
                    [
                        observed.recognition_observation()
                        for observed in observed_pages
                    ],
                    page_templates(config),
                    config.recognition,
                    layout_scorer=build_layout_scorer(
                        config,
                        reference_doc,
                        input_doc,
                        observed_pages,
                    ),
                )
            prepared = prepare_page(
                config,
                reference_doc,
                input_doc[page_number - 1],
                page_number,
                config_dir,
                page_type_override=page_type,
                observed=observed_pages[numbers.index(page_number)],
                match=(
                    recognition.matches.get(page_number)
                    if recognition is not None
                    else None
                ),
            )
        finally:
            input_doc.close()
    finally:
        reference_doc.close()

    if recognition is not None:
        prepared.warnings = dedupe(prepared.warnings + recognition.warnings)

    if prepared.status == "unrecognized":
        return StageResult(
            stage="mask",
            ok=False,
            data={"page": page_number, "page_type": prepared.match.page_type},
            warnings=dedupe(prepared.warnings),
            error="page type could not be determined",
        )
    if prepared.status == "no-fields" or not prepared.fields:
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
            warnings=dedupe(prepared.warnings),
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
                transform=prepared.transform,
                deskew=prepared.deskew,
                expected_fields=[item.field.name for item in prepared.fields],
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
    warnings = dedupe(
        prepared.warnings
        + list(masked.warnings)
        + list(report.warnings)
        + list(report.errors)
    )
    ok = bool(report.ok) and bool(verify.get("ok", True))
    error = None
    if not ok:
        error = (
            report.errors[0]
            if report.errors
            else "verification failed; inspect the field statuses"
        )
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
            "sanitize": masked.sanitize,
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
        error=error,
    )


def _masked_from_record(record: dict[str, Any]) -> tuple[MaskedDocument, int]:
    masked = MaskedDocument()
    page_records = record.get("pages")
    if isinstance(page_records, list):
        for page_record in page_records:
            page_number = int(page_record.get("page", 0))
            if page_number < 1:
                continue
            raw_transform = page_record.get("preprocess")
            page_result = PageMaskResult(
                page=page_number,
                page_type=page_record.get("page_type"),
                reference_page=page_record.get("reference_page"),
                fields=list(page_record.get("fields", [])),
                deskew=page_record.get("deskew"),
                transform=(
                    PageTransform.from_dict(raw_transform)
                    if raw_transform is not None
                    else None
                ),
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
    records = read_manifest(manifest_path)
    input_name = context.input_path.name
    input_resolved = context.input_path.resolve()
    matches = [
        record
        for record in records
        if record.get("input_path")
        and Path(str(record["input_path"])).resolve() == input_resolved
    ]
    if not matches:
        # Older manifests may only carry `input` (a basename). Accept that
        # fallback only when it identifies exactly one record; same-named
        # inputs from different directories are ambiguous.
        basename_matches = [
            record
            for record in records
            if record.get("input") == input_name
            or (
                record.get("input_path")
                and Path(str(record["input_path"])).name == input_name
            )
        ]
        if len(basename_matches) > 1:
            return StageResult(
                stage="verify",
                ok=False,
                error=(
                    f"ambiguous manifest records for {input_name} in {manifest_path}; "
                    "rerun with the input path used for the run"
                ),
            )
        matches = basename_matches
    if not matches:
        return StageResult(
            stage="verify",
            ok=False,
            error=f"no manifest record for {input_name} in {manifest_path}",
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
        warnings.extend(report.errors)
        record_ok = bool(report.ok)
        missing_pages: list[int] = []
        if int(record.get("manifest_version") or 1) >= 2:
            page_records = record.get("pages")
            recorded = (
                {
                    int(page_record.get("page", 0))
                    for page_record in page_records
                    if isinstance(page_record, dict)
                }
                if isinstance(page_records, list)
                else set()
            )
            missing_pages = [
                page_number
                for page_number in range(1, page_count + 1)
                if page_number not in recorded
            ]
        if missing_pages:
            record_ok = False
            message = (
                f"manifest is missing page record(s) "
                f"{', '.join(str(page) for page in missing_pages)} "
                f"for {record.get('input')}"
            )
            warnings.append(message)
            for page_number in missing_pages:
                all_pages[page_number] = {
                    "ok": False,
                    "old_removed": False,
                    "changed_outside_fields": 0.0,
                    "fields_checked": 0,
                    "fields_failed": 0,
                    "status": "missing-manifest-page",
                }
        missing_fields = record.get("missing_fields") or []
        if missing_fields:
            record_ok = False
            for row in missing_fields:
                if not isinstance(row, dict):
                    continue
                messages = row.get("verify_errors") or [
                    f"field {row.get('name', '?')} is routed to a missing page"
                ]
                warnings.extend(str(message) for message in messages)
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
    errors = [
        message
        for output in outputs
        for message in (output.get("verify", {}).get("errors") or [])
    ]
    error = None
    if not ok:
        error = errors[0] if errors else (warnings[-1] if warnings else None)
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
        warnings=dedupe(warnings),
        error=error,
    )
