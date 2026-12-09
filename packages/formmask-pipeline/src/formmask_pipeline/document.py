"""Multi-page document orchestration built on the page-level masking engine."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

from formmask_core import (
    Artifact,
    Config,
    FieldConfig,
    PageMatch,
    PageTransform,
    PipelineContext,
    StageError,
    StageResult,
    page_to_numpy,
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
from formmask_ocr import NativeTextEngine, OcrPage, extract_text
from formmask_pages import (
    LayoutRecognizer,
    RecognitionOutcome,
    recognize_document,
    recognize_page,
)
from formmask_pages import (
    PageObservation as RecognitionObservation,
)
from formmask_pipeline.routing import (
    fields_for_target_page,
    page_templates,
)
from formmask_preprocess import (
    PreprocessResult,
    apply_transform_to_image,
    preprocess_page,
)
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
    deskew: dict[str, Any] | None = None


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


def _preprocess_result(
    config: Config,
    target_page: pymupdf.Page,
) -> PreprocessResult:
    return preprocess_page(
        target_page,
        config.preprocess,
        dpi=config.reference_dpi,
    )


def normalized_target_image(
    target_page: pymupdf.Page,
    preprocess: PreprocessResult,
    dpi: int,
) -> np.ndarray:
    """Render the target page in the frame registration and anchors use."""
    image = page_to_numpy(target_page, dpi=dpi)
    return apply_transform_to_image(image, preprocess.transform, dpi=dpi)


@dataclass
class ObservedPage:
    """Preprocessing and text extraction for one page, reused by recognition."""

    page: int
    preprocess: PreprocessResult
    ocr: OcrPage
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return self.ocr.text

    @property
    def text_source(self) -> str:
        return self.ocr.engine

    @property
    def ocr_engine(self) -> str | None:
        return self.ocr.engine if self.ocr.engine != "native" else None

    def recognition_observation(self) -> RecognitionObservation:
        return RecognitionObservation(
            page=self.page,
            text=self.text,
            text_source=self.text_source,
            ocr_engine=self.ocr_engine,
        )


def observe_page(
    config: Config,
    target_page: pymupdf.Page,
    page_number: int,
) -> ObservedPage:
    """Preprocess a page and extract recognition text exactly once."""
    preprocess = _preprocess_result(config, target_page)
    recognition = config.recognition
    native = NativeTextEngine().extract(target_page)
    need_ocr = recognition.ocr == "always" or (
        recognition.ocr == "auto"
        and len(native.text.strip()) < recognition.ocr_min_chars
    )
    image = (
        normalized_target_image(target_page, preprocess, config.reference_dpi)
        if need_ocr
        else None
    )
    extraction = extract_text(
        target_page,
        mode=recognition.ocr,
        engine=recognition.ocr_engine,
        min_native_chars=recognition.ocr_min_chars,
        image=image,
        dpi=config.reference_dpi,
        native=native,
    )
    return ObservedPage(
        page=page_number,
        preprocess=preprocess,
        ocr=extraction.ocr,
        warnings=list(preprocess.warnings) + list(extraction.warnings),
    )


def build_layout_scorer(
    config: Config,
    reference_doc: pymupdf.Document,
    input_doc: pymupdf.Document,
    observed_pages: list[ObservedPage],
):
    """Build a lazy ORB layout scorer for unresolved document pages."""
    if not config.recognition.layout_fallback:
        return None
    templates = page_templates(config)
    if len(templates) <= 1:
        return None

    observed_by_page = {observed.page: observed for observed in observed_pages}
    recognizer: LayoutRecognizer | None = None

    def get_recognizer() -> LayoutRecognizer:
        nonlocal recognizer
        if recognizer is None:
            images = {}
            for template in templates:
                if 1 <= template.reference_page <= reference_doc.page_count:
                    images[template.page_type] = page_to_numpy(
                        reference_doc[template.reference_page - 1],
                        dpi=config.reference_dpi,
                    )
            recognizer = LayoutRecognizer.from_images(templates, images)
        return recognizer

    def score(page_number: int) -> list[dict[str, Any]]:
        observed = observed_by_page.get(page_number)
        if observed is None or page_number < 1 or page_number > input_doc.page_count:
            return []
        scorer = get_recognizer()
        if not scorer.templates:
            return []
        image = normalized_target_image(
            input_doc[page_number - 1],
            observed.preprocess,
            config.reference_dpi,
        )
        return scorer.score(image)

    return score


def recognize_path(config: Config, input_path: Path) -> RecognitionOutcome:
    """Observe and recognize every page in a PDF without masking it."""
    input_doc = pymupdf.open(str(input_path))
    try:
        observed_pages = [
            observe_page(config, input_doc[index], index + 1)
            for index in range(input_doc.page_count)
        ]
        reference_doc = None
        try:
            try:
                reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
                layout_scorer = build_layout_scorer(
                    config,
                    reference_doc,
                    input_doc,
                    observed_pages,
                )
            except Exception:  # noqa: BLE001 - recognition still works without layout
                layout_scorer = None
            return recognize_document(
                [observed.recognition_observation() for observed in observed_pages],
                page_templates(config),
                config.recognition,
                layout_scorer=layout_scorer,
            )
        finally:
            if reference_doc is not None:
                reference_doc.close()
    finally:
        input_doc.close()


def _fields_outside_page(
    preprocess: PreprocessResult,
    fields: list[ResolvedField],
) -> list[str]:
    width = preprocess.transform.normalized_width
    height = preprocess.transform.normalized_height
    if width is None or height is None:
        return []
    names = []
    for resolved in fields:
        x0, y0, x1, y1 = resolved.box
        if x0 < -1.0 or y0 < -1.0 or x1 > width + 1.0 or y1 > height + 1.0:
            names.append(resolved.field.name)
    return names


def _register_and_resolve(
    config: Config,
    reference_page: pymupdf.Page,
    target_page: pymupdf.Page,
    page_number: int,
    config_dir: Path,
    preprocess: PreprocessResult,
    fields: list[FieldConfig],
    page_type: str,
    reference_number: int,
) -> tuple[Registration, list[ResolvedField], list[str]]:
    target_image = normalized_target_image(target_page, preprocess, config.reference_dpi)
    registration = register_reference_to_target(
        reference_page,
        target_page,
        config.reference_dpi,
        tgt_image=target_image,
    )
    warnings: list[str] = []
    if registration.warning:
        warnings.append(registration.warning)
    resolved: list[ResolvedField] = []
    for field_config in fields:
        box, score, warning = resolve_field_box(
            field_config,
            target_page,
            config,
            registration,
            config_dir,
            tgt_image=target_image,
        )
        if warning:
            warnings.append(warning)
        if box is None:
            warnings.append(f"could not locate field {field_config.name}")
            continue
        resolved.append(
            ResolvedField(
                field=field_config,
                box=box,
                anchor_score=score,
                page_type=page_type,
                reference_page=reference_number,
                box_source=preprocess.transform.unmap_box(box),
            )
        )
    return registration, resolved, warnings


def prepare_page(
    config: Config,
    reference_doc: pymupdf.Document,
    target_page: pymupdf.Page,
    page_number: int,
    config_dir: Path,
    page_type_override: str | None = None,
    observed: ObservedPage | None = None,
    match: PageMatch | None = None,
) -> PreparedPage:
    """Recognize, register and locate fields for one target page.

    ``DocumentPipeline`` passes a precomputed observation and document-level
    match.  Single-page callers (stage mask, doctor) omit them and fall back to
    per-page observation/recognition.
    """
    templates = page_templates(config)
    if observed is None:
        observed = observe_page(config, target_page, page_number)
    preprocess = observed.preprocess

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
    elif match is None:
        mapped = config.recognition.page_map.get(page_number)
        if mapped is not None:
            if config.page_template(mapped) is None:
                raise StageError(f"unknown page type {mapped!r} in page_map")
            match = PageMatch(
                page=page_number,
                page_type=mapped,
                confidence=1.0,
                method="override",
                candidates=[
                    {"page_type": mapped, "confidence": 1.0, "method": "override"}
                ],
            )
        else:
            match = recognize_page(
                page_number,
                observed.text,
                templates,
                config.recognition,
            )
    else:
        match.page = page_number
    match.text_source = observed.text_source
    match.ocr_engine = observed.ocr_engine

    prepared = PreparedPage(
        page=page_number,
        match=match,
        transform=preprocess.transform,
        warnings=list(observed.warnings) + list(match.warnings),
        text_excerpt=observed.text.strip()[:240],
        deskew=preprocess.deskew.to_manifest(page_number) if preprocess.raster else None,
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

    reference_page = reference_doc[template.reference_page - 1]
    registration, resolved, field_warnings = _register_and_resolve(
        config,
        reference_page,
        target_page,
        page_number,
        config_dir,
        preprocess,
        fields,
        match.page_type,
        template.reference_page,
    )
    prepared.registration = registration
    prepared.warnings.extend(field_warnings)

    # A content crop must never cut through a configured field.  If it does,
    # retry once without cropping rather than silently mask the wrong region.
    outside = _fields_outside_page(preprocess, resolved)
    if outside and preprocess.transform.crop_box:
        prepared.warnings.append(
            f"page {page_number}: content crop would exclude field(s) "
            f"{', '.join(outside)}; leaving page geometry uncropped"
        )
        preprocess = preprocess_page(
            target_page,
            dataclass_replace(config.preprocess, crop="off"),
            dpi=config.reference_dpi,
        )
        prepared.warnings.extend(preprocess.warnings)
        prepared.transform = preprocess.transform
        prepared.deskew = (
            preprocess.deskew.to_manifest(page_number) if preprocess.raster else None
        )
        registration, resolved, field_warnings = _register_and_resolve(
            config,
            reference_page,
            target_page,
            page_number,
            config_dir,
            preprocess,
            fields,
            match.page_type,
            template.reference_page,
        )
        prepared.registration = registration
        prepared.warnings.extend(field_warnings)
        outside = _fields_outside_page(preprocess, resolved)
    if outside:
        prepared.warnings.append(
            f"page {page_number}: field(s) {', '.join(outside)} fall outside "
            "the target page"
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
        recognition_warnings: list[str] = []
        reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
        try:
            input_doc = pymupdf.open(str(context.input_path))
            try:
                page_count = input_doc.page_count
                observed_pages = [
                    observe_page(config, input_doc[index], index + 1)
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
                transform=page.transform,
                deskew=page.deskew,
            )
            for page in prepared_pages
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
                deskew = page_result.deskew or prepared.deskew
                warnings.extend(page_result.warnings)
                if fields:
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
                            "ok": True,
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
            + recognition_warnings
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
                    metrics={
                        "identity": outcome.transform.is_identity,
                        "rotation_deg": outcome.transform.rotation_deg,
                        "crop_box": (
                            list(outcome.transform.crop_box)
                            if outcome.transform.crop_box is not None
                            else None
                        ),
                        "deskew_deg": outcome.transform.deskew_deg,
                    },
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
                mask_ok = all(
                    str(row.get("status", "")).split("-verify-failed")[0]
                    not in ("outside-page", "degenerate-box")
                    for row in outcome.fields
                )
                results.append(
                    StageResult(
                        stage="mask",
                        ok=mask_ok,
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
                        error=None
                        if mask_ok
                        else "one or more field boxes could not be masked",
                    )
                )
            results.append(
                StageResult(
                    stage="verify",
                    ok=bool(
                        outcome.verify.get(
                            "ok", outcome.verify.get("old_removed", True)
                        )
                    ),
                    data={"page": outcome.page, **outcome.verify},
                    metrics={
                        "ok": outcome.verify.get("ok"),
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
            observed_pages = [
                observe_page(config, input_doc[number - 1], number)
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
        prepared.warnings = _dedupe(prepared.warnings + recognition.warnings)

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
                transform=prepared.transform,
                deskew=prepared.deskew,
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
        warnings.extend(report.errors)
        record_ok = bool(report.ok)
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
        warnings=_dedupe(warnings),
        error=error,
    )
