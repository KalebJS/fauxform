"""PII candidate detection stage."""

from __future__ import annotations

from typing import Any

import pymupdf

from fauxform_core import PipelineContext, StageError, StageResult, page_to_numpy
from fauxform_entities import infer_entities
from fauxform_ocr import NativeTextEngine, extract_text
from fauxform_pages import recognize_document
from fauxform_pipeline.observe import (
    build_layout_scorer,
    document_bookmarks,
    normalized_target_image,
    observe_page,
)
from fauxform_pipeline.pii import detect_candidates, word_boxes
from fauxform_pipeline.routing import page_templates, reference_page_for
from fauxform_pipeline.stages._common import _open_page
from fauxform_pipeline.util import dedupe
from fauxform_registration import register_reference_to_target


def stage_pii(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    scan_source = str(options.get("scan_source") or "target")
    if scan_source not in ("reference", "target"):
        return StageResult(
            stage="pii",
            ok=False,
            error=f"scan_source must be reference or target, got {scan_source!r}",
        )
    if scan_source == "reference" and config is None:
        return StageResult(
            stage="pii",
            ok=False,
            error="reference-page PII scans require a config",
        )
    detector_name = str(
        options.get("detector")
        or (config.pii.detector if config is not None else "forms")
    )
    language = str(
        options.get("language")
        or (config.pii.language if config is not None else "en")
    )
    model = options.get("model")
    if model is None and config is not None:
        model = config.pii.model
    page_type = options.get("page_type")
    warnings: list[str] = []
    registration = None
    transform = None
    words: list[tuple[str, list[float]]] = []

    if config is None:
        with _open_page(context.input_path, page_number) as (_doc, page):
            native = NativeTextEngine().extract(page)
            need_ocr = len(native.text.strip()) < 20
            image = page_to_numpy(page, dpi=300) if need_ocr else None
            extraction = extract_text(
                page,
                mode="auto",
                engine="auto",
                image=image,
                dpi=300,
                native=native,
                language=str(options.get("language") or "eng"),
            )
            ocr = extraction.ocr
            warnings.extend(extraction.warnings)
            words = word_boxes(page, ocr)
    elif scan_source == "reference":
        # The scanned PDF is the reference page itself.  Its word boxes are
        # already reference boxes; do not register it to itself or interpret
        # its page number as a target page.
        if page_type is not None and config.page_template(str(page_type)) is None:
            return StageResult(
                stage="pii",
                ok=False,
                data={
                    "page": page_number,
                    "page_type": page_type,
                    "candidates": [],
                },
                error=f"unknown page type {page_type!r}",
            )
        with _open_page(context.input_path, page_number) as (_doc, page):
            native = NativeTextEngine().extract(page)
            need_ocr = len(native.text.strip()) < config.recognition.ocr_min_chars
            image = page_to_numpy(page, dpi=300) if need_ocr else None
            extraction = extract_text(
                page,
                mode=config.recognition.ocr,
                engine=config.recognition.ocr_engine,
                min_native_chars=config.recognition.ocr_min_chars,
                image=image,
                dpi=300,
                native=native,
                language=config.recognition.ocr_language,
            )
            ocr = extraction.ocr
            warnings.extend(extraction.warnings)
            words = word_boxes(page, ocr)
        if page_type is None:
            for template in page_templates(config):
                if template.reference_page == page_number:
                    page_type = template.page_type
                    break
    else:
        with _open_page(context.input_path, page_number) as (input_doc, page):
            all_pages = bool(config.recognition.sequence)
            numbers = (
                list(range(1, input_doc.page_count + 1))
                if all_pages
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
            for observed in observed_pages:
                warnings.extend(observed.warnings)
            observed = observed_pages[numbers.index(page_number)]
            ocr = observed.ocr
            transform = observed.preprocess.transform

            reference_doc = None
            try:
                try:
                    reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
                except Exception as exc:  # noqa: BLE001 - diagnostics must continue
                    warnings.append(
                        f"reference PDF unavailable: {type(exc).__name__}: {exc}"
                    )
                layout_scorer = None
                if reference_doc is not None:
                    try:
                        layout_scorer = build_layout_scorer(
                            config,
                            reference_doc,
                            input_doc,
                            observed_pages,
                        )
                    except Exception as exc:  # noqa: BLE001 - diagnostics must continue
                        warnings.append(
                            f"layout fallback unavailable: {type(exc).__name__}: {exc}"
                        )

                outcome = recognize_document(
                    [observed.recognition_observation() for observed in observed_pages],
                    page_templates(config),
                    config.recognition,
                    layout_scorer=layout_scorer,
                )
                warnings.extend(outcome.warnings)
                if page_type is None:
                    match = outcome.matches.get(page_number)
                    page_type = match.page_type if match is not None else None

                if page_type is not None:
                    if config.page_template(page_type) is None:
                        raise StageError(f"unknown page type {page_type!r}")
                    if reference_doc is not None:
                        try:
                            reference_page = reference_page_for(config, page_type)
                            target_image = normalized_target_image(
                                page,
                                observed.preprocess,
                                config.reference_dpi,
                            )
                            registration = register_reference_to_target(
                                reference_doc[reference_page - 1],
                                page,
                                config.reference_dpi,
                                tgt_image=target_image,
                            )
                        except Exception as exc:  # noqa: BLE001 - box mapping is optional
                            warnings.append(
                                "reference registration failed; PII boxes cannot "
                                f"become fields yet: {type(exc).__name__}: {exc}"
                            )
                        if registration is not None and registration.warning:
                            warnings.append(registration.warning)
                else:
                    warnings.append(
                        "page type could not be determined; PII candidates have no "
                        "reference-page box and cannot be accepted as fields"
                    )
            finally:
                if reference_doc is not None:
                    reference_doc.close()

            words = word_boxes(page, ocr)

    min_confidence = options.get("min_confidence")
    if min_confidence is None and config is not None:
        min_confidence = config.pii.min_confidence

    try:
        candidates, mapped, detection_warnings = detect_candidates(
            ocr.text,
            words,
            page=page_number,
            page_type=page_type,
            transform=transform,
            registration=registration,
            config=config,
            detector=detector_name,
            language=language,
            model=model,
            min_confidence=min_confidence,
            ocr_engine=ocr.engine,
            reference_frame=scan_source == "reference",
            scan_source=scan_source,
        )
        warnings.extend(detection_warnings)
    except Exception as exc:  # noqa: BLE001 - optional detectors fail in many ways
        message = f"{detector_name} PII detection failed: {type(exc).__name__}: {exc}"
        return StageResult(
            stage="pii",
            ok=False,
            data={"page": page_number, "page_type": page_type, "candidates": []},
            warnings=dedupe(warnings + [message]),
            error=message,
        )

    counts: dict[str, int] = {}
    for candidate in candidates:
        counts[candidate.pii_type] = counts.get(candidate.pii_type, 0) + 1

    candidate_rows = [candidate.to_dict() for candidate in candidates]
    existing_keys = (
        [
            field.generator.get("key")
            for field in config.fields
            if field.generator.get("key")
        ]
        if config is not None
        else []
    )
    entities = infer_entities(
        candidate_rows,
        existing_keys=existing_keys,
        threshold=(
            config.pii.entity_match_threshold if config is not None else 0.8
        ),
    )

    return StageResult(
        stage="pii",
        ok=True,
        data={
            "page": page_number,
            "page_type": page_type,
            "detector": detector_name,
            "scan_source": scan_source,
            "text_source": ocr.engine,
            "preprocess": transform.to_dict() if transform is not None else None,
            "registration": registration.to_dict() if registration is not None else None,
            "candidates": candidate_rows,
            "entities": [entity.to_dict() for entity in entities],
        },
        metrics={
            "candidate_count": len(candidates),
            "by_type": counts,
            "mapped_boxes": mapped,
            "text_chars": len(ocr.text.strip()),
            "engine": ocr.engine,
        },
        warnings=dedupe(warnings),
    )
