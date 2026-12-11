"""Multi-page document orchestration built on the page-level masking engine."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import pymupdf

from formmask_core import (
    Config,
    FieldConfig,
    PageMatch,
    PageTransform,
    PipelineContext,
    StageError,
)
from formmask_entities import infer_entities
from formmask_generators import ValueCache, seed_for
from formmask_masking import (
    STRUCTURAL_STATUSES,
    MaskedDocument,
    verify_document,
)
from formmask_pages import recognize_document
from formmask_pipeline.dynamic import ParsePlan, apply_dynamic_parse
from formmask_pipeline.mask_pages import mask_prepared_pages
from formmask_pipeline.observe import (
    build_layout_scorer,
    document_bookmarks,
    observe_page,
)
from formmask_pipeline.pii import detect_candidates, word_boxes
from formmask_pipeline.prepare import PreparedPage, _registration_dict, prepare_page
from formmask_pipeline.routing import (
    fields_for_absent_page_types,
    fields_for_missing_pages,
    fields_for_page_type_mismatches,
    page_templates,
    reference_page_for_field,
)
from formmask_pipeline.util import dedupe
from formmask_registration import Registration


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
    pii_candidates: list[dict[str, Any]] = field(default_factory=list)
    deskew: dict[str, Any] | None = None
    parse: ParsePlan | None = None
    text_excerpt: str = ""
    verify: dict[str, Any] = field(
        default_factory=lambda: {
            "ok": True,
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


_MASKED_STATUS_PREFIXES = ("replaced", "erased", "overlay")


def _row_was_masked(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "")
    if status.endswith("-verify-failed"):
        return False
    return status.startswith(_MASKED_STATUS_PREFIXES)


def _page_status(prepared_status: str, fields: list[dict[str, Any]]) -> str:
    """Return a page status that reflects whether any row actually masked."""
    if not fields:
        return prepared_status
    if any(_row_was_masked(row) for row in fields):
        return "masked"
    return "masking-failed"


def _row_verify_counted(row: dict[str, Any]) -> bool:
    """Mirror verify_document's decision to count one manifest field row."""
    status = str(row.get("status") or "")
    if status.endswith("-verify-failed"):
        status = status[: -len("-verify-failed")]
    return row.get("verify", True) is not False or status in STRUCTURAL_STATUSES


def _row_verify_failed(row: dict[str, Any]) -> bool:
    return str(row.get("status") or "").endswith("-verify-failed")


def _masked_rows(
    masked: MaskedDocument, prepared: PreparedPage
) -> list[dict[str, Any]]:
    """Return the manifest rows verification checked for one prepared page."""
    result = masked.page_results.get(prepared.page - 1)
    return list(result.fields) if result is not None else []


def _policy_row_counts(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (newly checked, newly failed) rows for a policy failure.

    Rows routed to a page were already counted by verification, but may not
    have failed its visual checks.  Only increment the counters for work the
    summary has not already accounted for.
    """
    return (
        sum(1 for row in rows if not _row_verify_counted(row)),
        sum(1 for row in rows if not _row_verify_failed(row)),
    )


def _unrouted_row(
    config: Config,
    field: FieldConfig,
    status: str,
    message: str,
) -> dict[str, Any]:
    """Build a manifest row for a configured field that could not be routed."""
    return {
        "name": field.name,
        "page": field.page,
        "kind": field.kind,
        "box_ref": field.box,
        "box_target": None,
        "box_source": None,
        "old_text": "",
        "new_text": "",
        "generator": field.generator.get("type", "blank"),
        "status": status,
        "verify": field.verify,
        "redaction_style": field.redaction_style,
        "source": field.source,
        "pii_type": field.pii_type,
        "confidence": field.confidence,
        "image_backed": False,
        "visible_patch": False,
        "old_widget_values": [],
        "raster_fallback": False,
        "page_type": field.page_type,
        "reference_page": reference_page_for_field(config, field),
        "anchor_score": None,
        "verify_errors": [message],
    }


class DocumentPipeline:
    """Run recognition, per-page registration, masking and verification."""

    def __init__(self, context: PipelineContext) -> None:
        self.context = context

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
        stem = context.output_stem or context.input_path.stem
        output_path = context.out_dir / f"{stem}.masked.pdf"
        sha_in = hashlib.sha256(context.input_path.read_bytes()).hexdigest()

        prepared_pages: list[PreparedPage] = []
        recognition_warnings: list[str] = []
        pii_warnings: list[str] = []
        pii_by_page: dict[int, list[dict[str, Any]]] = {}
        reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
        try:
            input_doc = pymupdf.open(str(context.input_path))
            try:
                page_count = input_doc.page_count
                bookmarks = document_bookmarks(input_doc)
                observed_pages = [
                    observe_page(
                        config,
                        input_doc[index],
                        index + 1,
                        bookmark=bookmarks.get(index + 1),
                    )
                    for index in range(page_count)
                ]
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
                recognition_warnings.extend(recognition.warnings)
                for observed in observed_pages:
                    prepared_pages.append(
                        prepare_page(
                            config,
                            reference_doc,
                            input_doc[observed.page - 1],
                            observed.page,
                            config_dir,
                            observed=observed,
                            match=recognition.matches[observed.page],
                        )
                    )
                apply_dynamic_parse(
                    config,
                    prepared_pages,
                    target_doc=input_doc,
                    reference_doc=reference_doc,
                )
                # Dynamic detection runs inside apply_dynamic_parse and is
                # applied by the parse policy, not the advisory scan below.
                for prepared in prepared_pages:
                    if prepared.pii_candidates:
                        pii_by_page.setdefault(prepared.page, []).extend(
                            prepared.pii_candidates
                        )
                if config.pii.scan_on_run:
                    observed_by_page = {item.page: item for item in observed_pages}
                    for prepared in prepared_pages:
                        if prepared.parse is not None:
                            # A dynamic page already ran its policy detectors
                            # (and may have been fully redacted).  Do not queue
                            # duplicate advisory candidates for it.
                            continue
                        observed = observed_by_page[prepared.page]
                        ocr_transform = observed.preprocess.transform
                        if (
                            observed.ocr.engine != "native"
                            and prepared.transform != ocr_transform
                            and ocr_transform.crop_box is not None
                            and prepared.transform.crop_box is None
                        ):
                            # prepare_page retried without the content crop after
                            # OCR ran.  External OCR word boxes are in the old
                            # cropped raster frame; re-observe on the frame that
                            # masking actually uses so PII boxes stay aligned.
                            retry_config = dataclass_replace(
                                config,
                                preprocess=dataclass_replace(
                                    config.preprocess,
                                    crop="off",
                                ),
                            )
                            observed = observe_page(
                                retry_config,
                                input_doc[prepared.page - 1],
                                prepared.page,
                                bookmark=bookmarks.get(prepared.page),
                            )
                            observed_by_page[prepared.page] = observed
                        try:
                            candidates, _, scan_warnings = detect_candidates(
                                observed.ocr.text,
                                word_boxes(
                                    input_doc[prepared.page - 1],
                                    observed.ocr,
                                ),
                                page=prepared.page,
                                page_type=prepared.match.page_type,
                                transform=prepared.transform,
                                registration=prepared.registration,
                                config=config,
                                detector=config.pii.detector,
                                language=config.pii.language,
                                model=config.pii.model,
                                min_confidence=config.pii.min_confidence,
                                ocr_engine=observed.ocr.engine,
                            )
                        except Exception as exc:  # noqa: BLE001 - scan is advisory
                            pii_warnings.append(
                                f"page {prepared.page}: PII scan failed: "
                                f"{type(exc).__name__}: {exc}"
                            )
                            continue
                        pii_by_page.setdefault(prepared.page, []).extend(
                            candidate.to_dict() for candidate in candidates
                        )
                        pii_warnings.extend(
                            f"page {prepared.page}: {warning}"
                            for warning in scan_warnings
                        )
            finally:
                input_doc.close()
        finally:
            reference_doc.close()

        pii_candidates_flat = [
            candidate
            for page_candidates in pii_by_page.values()
            for candidate in page_candidates
        ]
        pii_entities = infer_entities(
            pii_candidates_flat,
            existing_keys=(
                field.generator.get("key")
                for field in config.fields
                if field.generator.get("key")
            ),
            threshold=config.pii.entity_match_threshold,
        )
        pii_entity_rows = [entity.to_dict() for entity in pii_entities]

        cache = ValueCache(
            seed_for(config.name, context.input_path.name, context.seed),
            field_generators=[field.generator for field in config.fields],
        )
        recognized_page_types = {
            prepared.page: prepared.match.page_type for prepared in prepared_pages
        }
        missing_rows: list[dict[str, Any]] = []
        for missing_field in fields_for_missing_pages(config, page_count):
            message = (
                f"field {missing_field.name}: target page {missing_field.page} "
                f"is not present (document has {page_count} page(s))"
            )
            missing_rows.append(
                _unrouted_row(config, missing_field, "page-not-present", message)
            )

        mismatch_rows: list[dict[str, Any]] = []
        for mismatch_field, actual_type in fields_for_page_type_mismatches(
            config, page_count, recognized_page_types
        ):
            if actual_type is None:
                message = (
                    f"field {mismatch_field.name}: pinned to page "
                    f"{mismatch_field.page} as {mismatch_field.page_type!r}, but "
                    "that page was not recognized"
                )
            else:
                message = (
                    f"field {mismatch_field.name}: pinned to page "
                    f"{mismatch_field.page} as {mismatch_field.page_type!r}, but "
                    f"the page was recognized as {actual_type!r}"
                )
            mismatch_rows.append(
                _unrouted_row(
                    config, mismatch_field, "page-type-mismatch", message
                )
            )

        absent_fields = fields_for_absent_page_types(
            config, recognized_page_types
        )
        absent_types = sorted({field.page_type for field in absent_fields})
        routing_warnings = [
            f"page type {page_type!r} has configured fields but no page in "
            "this document was recognized as that type; those fields were "
            "not applied"
            for page_type in absent_types
        ]
        routing_rows = missing_rows + mismatch_rows
        masked = mask_prepared_pages(
            context.input_path,
            output_path,
            config,
            prepared_pages,
            cache,
        )
        report = verify_document(
            context.input_path,
            output_path,
            masked,
            page_count,
        )
        if routing_rows:
            # A configured field routed to a page that is not in this document
            # or was recognized as another type would otherwise disappear from
            # the manifest and pass silently.
            report.ok = False
            messages = [
                str((row.get("verify_errors") or [""])[0]) for row in routing_rows
            ]
            report.errors.extend(messages)
            report.warnings.extend(messages)
            report.summary["ok"] = False
            report.summary["old_removed"] = False
            report.summary["fields_checked"] = (
                int(report.summary.get("fields_checked", 0)) + len(routing_rows)
            )
            report.summary["fields_failed"] = (
                int(report.summary.get("fields_failed", 0)) + len(routing_rows)
            )
            report.summary["errors"] = list(report.errors)

        # Unrecognized pages and identity registration are warnings by default,
        # but configured fields may then be unmasked or misplaced.  Fail
        # verification unless the caller explicitly accepts the risk.
        policy_errors: list[str] = []
        policy_checked = 0
        policy_failed = 0
        counted_absent_fields = 0
        unrecognized_pages: list[PreparedPage] = []
        registration_failed_pages: list[PreparedPage] = []
        if config.fields and not context.allow_unrecognized:
            unrecognized_pages = [
                prepared
                for prepared in prepared_pages
                if prepared.status == "unrecognized"
            ]
            for prepared in unrecognized_pages:
                message = (
                    f"page {prepared.page}: page type could not be determined; "
                    "configured fields may be unmasked (pass --allow-unrecognized "
                    "to accept)"
                )
                policy_errors.append(message)
                report.pages[prepared.page] = {
                    **report.pages.get(prepared.page, {}),
                    "ok": False,
                    "status": "unrecognized",
                }
            if unrecognized_pages:
                checked, failed = _policy_row_counts(
                    [
                        row
                        for prepared in unrecognized_pages
                        for row in _masked_rows(masked, prepared)
                    ]
                )
                policy_checked += checked
                policy_failed += failed
                # An unrecognized page could have been any configured page
                # type, so unpinned fields whose type never appears are also
                # at risk.
                counted_absent_fields = len(absent_fields)
                policy_checked += counted_absent_fields
                policy_failed += counted_absent_fields
        if context.require_registration:
            registration_failed_pages = [
                prepared
                for prepared in prepared_pages
                if prepared.fields
                and prepared.registration is not None
                and prepared.registration.warning
            ]
            for prepared in registration_failed_pages:
                warning = prepared.registration.warning if prepared.registration else ""
                message = (
                    f"page {prepared.page}: registration quality is insufficient "
                    f"({warning}); configured fields may be misplaced"
                )
                policy_errors.append(message)
                report.pages[prepared.page] = {
                    **report.pages.get(prepared.page, {}),
                    "ok": False,
                    "status": "registration-failed",
                }
            checked, failed = _policy_row_counts(
                [
                    row
                    for prepared in registration_failed_pages
                    for row in _masked_rows(masked, prepared)
                ]
            )
            policy_checked += checked
            policy_failed += failed
        absent_policy = bool(context.require_page_types and absent_fields)
        if absent_policy:
            remaining_absent_fields = len(absent_fields) - counted_absent_fields
            policy_checked += remaining_absent_fields
            policy_failed += remaining_absent_fields
            for page_type in absent_types:
                names = [
                    field.name
                    for field in absent_fields
                    if field.page_type == page_type
                ]
                policy_errors.append(
                    f"page type {page_type!r} has configured fields "
                    f"({', '.join(names)}) but no page in this document was "
                    "recognized as that type"
                )
        if policy_errors:
            report.ok = False
            report.errors.extend(policy_errors)
            report.warnings.extend(policy_errors)
            report.summary["ok"] = False
            report.summary["old_removed"] = False
            report.summary["fields_checked"] = (
                int(report.summary.get("fields_checked", 0)) + policy_checked
            )
            report.summary["fields_failed"] = (
                int(report.summary.get("fields_failed", 0)) + policy_failed
            )
            report.summary["errors"] = list(report.errors)
            if unrecognized_pages:
                report.summary["unrecognized_pages"] = len(unrecognized_pages)
            if registration_failed_pages:
                report.summary["registration_failed_pages"] = len(
                    registration_failed_pages
                )
            if absent_policy:
                report.summary["absent_page_types"] = len(absent_types)

        outcomes: list[PageOutcome] = []
        for prepared in prepared_pages:
            page_result = masked.page_results.get(prepared.page - 1)
            fields: list[dict[str, Any]] = []
            deskew = None
            status = prepared.status
            warnings = list(prepared.warnings)
            if page_result is not None:
                fields = page_result.fields
                deskew = page_result.deskew or prepared.deskew
                warnings.extend(page_result.warnings)
                status = _page_status(prepared.status, fields)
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
                    pii_candidates=pii_by_page.get(prepared.page, []),
                    deskew=deskew,
                    parse=prepared.parse,
                    text_excerpt=prepared.text_excerpt,
                    verify=report.pages.get(
                        prepared.page,
                        {
                            "ok": True,
                            "old_removed": True,
                            "changed_outside_fields": 0.0,
                            "fields_checked": 0,
                            "fields_failed": 0,
                            "status": "not-masked",
                        },
                    ),
                    warnings=dedupe(warnings),
                )
            )

        sha_out = hashlib.sha256(output_path.read_bytes()).hexdigest()
        page_records = [self._page_record(outcome) for outcome in outcomes]
        all_fields = [row for outcome in outcomes for row in outcome.fields]
        all_fields.extend(routing_rows)
        all_pii = [
            candidate
            for outcome in outcomes
            for candidate in outcome.pii_candidates
        ]
        review_required = any(
            outcome.parse is not None
            and (outcome.parse.fallback or outcome.parse.review_required)
            for outcome in outcomes
        )
        all_deskew = [outcome.deskew for outcome in outcomes if outcome.deskew is not None]
        first_registration = next(
            (outcome.registration for outcome in outcomes if outcome.registration is not None),
            None,
        )
        warnings = dedupe(
            [warning for outcome in outcomes for warning in outcome.warnings]
            + recognition_warnings
            + routing_warnings
            + pii_warnings
            + list(report.warnings)
            + list(report.errors)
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
            "review_required": review_required,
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
            "sanitize": masked.sanitize,
            "fields": all_fields,
            "missing_fields": routing_rows,
            "pii_candidates": all_pii,
            "entities": pii_entity_rows,
            "verify": report.summary,
            "warnings": warnings,
            "elapsed_s": round(time.perf_counter() - started, 2),
        }

        return DocumentResult(record=record)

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
            "parse": outcome.parse.to_dict() if outcome.parse is not None else None,
            "fields": outcome.fields,
            "pii_candidates": outcome.pii_candidates,
            "verify": outcome.verify,
            "warnings": outcome.warnings,
        }
