"""Page-type recognition stage."""

from __future__ import annotations

from typing import Any

from fauxform_core import PageMatch, PipelineContext, StageError, StageResult
from fauxform_core.config import RecognitionConfig
from fauxform_ocr import NativeTextEngine
from fauxform_pages import recognize_page
from fauxform_pipeline.observe import page_heading, recognize_pages
from fauxform_pipeline.routing import page_templates
from fauxform_pipeline.stages._common import _open_page
from fauxform_pipeline.util import dedupe


def stage_recognize(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    warnings: list[str] = []

    if config is None:
        with _open_page(context.input_path, page_number) as (_doc, page):
            native = NativeTextEngine().extract(page)
            text = native.text
            heading = page_heading(native)
        match = recognize_page(
            page_number,
            text,
            [],
            RecognitionConfig(),
            heading=heading,
        )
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
        outcome, observed_pages, layout_warnings = recognize_pages(
            config,
            input_doc,
            numbers,
        )
        warnings.extend(layout_warnings)
        for observed in observed_pages:
            warnings.extend(observed.warnings)

        warnings.extend(outcome.warnings)
        match = outcome.matches.get(page_number)
        if match is None:
            observed_heading = next(
                (
                    observed.heading
                    for observed in observed_pages
                    if observed.page == page_number
                ),
                None,
            )
            match = recognize_page(
                page_number,
                "",
                templates,
                config.recognition,
                heading=observed_heading,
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
        warnings=dedupe(warnings),
    )
