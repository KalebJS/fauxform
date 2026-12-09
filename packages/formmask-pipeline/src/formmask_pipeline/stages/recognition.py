"""Page-type recognition stage."""

from __future__ import annotations

from typing import Any

import pymupdf

from formmask_core import PageMatch, PipelineContext, StageError, StageResult
from formmask_core.config import RecognitionConfig
from formmask_ocr import NativeTextEngine
from formmask_pages import recognize_document, recognize_page
from formmask_pipeline.observe import (
    build_layout_scorer,
    document_bookmarks,
    observe_page,
)
from formmask_pipeline.routing import page_templates
from formmask_pipeline.stages._common import _dedupe, _open_page


def stage_recognize(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    warnings: list[str] = []

    if config is None:
        with _open_page(context.input_path, page_number) as (_doc, page):
            text = NativeTextEngine().extract(page).text
        match = recognize_page(page_number, text, [], RecognitionConfig())
        data = match.to_dict()
        data["text_excerpt"] = text.strip()[:240]
        return StageResult(
            stage="recognize",
            ok=True,
            data=data,
            metrics={
                "page_type": match.page_type,
                "confidence": match.confidence,
                "method": match.method,
            },
            warnings=list(match.warnings),
        )

    templates = page_templates(config)
    # A declared sequence needs every page to decide repeats and boundaries.
    all_pages = bool(config.recognition.sequence)
    with _open_page(context.input_path, page_number) as (input_doc, _selected):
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
            except Exception as exc:  # noqa: BLE001 - diagnostic stage must report
                layout_scorer = None
                warnings.append(
                    f"layout fallback unavailable: {type(exc).__name__}: {exc}"
                )

            outcome = recognize_document(
                [observed.recognition_observation() for observed in observed_pages],
                templates,
                config.recognition,
                layout_scorer=layout_scorer,
            )
        finally:
            if reference_doc is not None:
                reference_doc.close()

        warnings.extend(outcome.warnings)
        match = outcome.matches.get(page_number)
        if match is None:
            match = recognize_page(
                page_number,
                "",
                templates,
                config.recognition,
            )

        override = options.get("page_type")
        if override is not None:
            if config.page_template(override) is None:
                raise StageError(f"unknown page type {override!r}")
            match = PageMatch(
                page=page_number,
                page_type=override,
                confidence=1.0,
                method="override",
                candidates=[
                    {"page_type": override, "confidence": 1.0, "method": "override"}
                ],
                warnings=list(match.warnings),
                text_source=match.text_source,
                ocr_engine=match.ocr_engine,
            )

        data = match.to_dict()
        observed_by_page = {observed.page: observed for observed in observed_pages}
        data["text_excerpt"] = observed_by_page[page_number].text.strip()[:240]
        if all_pages:
            data["document"] = {
                "page_count": len(observed_pages),
                "pages": [
                    outcome.matches[number].to_dict()
                    for number in numbers
                    if number in outcome.matches
                ],
                "layout_pages": sorted(outcome.layout_candidates),
            }
        warnings.extend(match.warnings)

    return StageResult(
        stage="recognize",
        ok=True,
        data=data,
        metrics={
            "page_type": match.page_type,
            "confidence": match.confidence,
            "method": match.method,
            "text_source": match.text_source,
            "ocr_engine": match.ocr_engine,
        },
        warnings=_dedupe(warnings),
    )
