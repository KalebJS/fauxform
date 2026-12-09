"""Shared helpers for built-in pipeline stages."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pymupdf

from formmask_core import Config, PipelineContext, StageError
from formmask_pipeline.observe import recognize_pages
from formmask_pipeline.routing import page_templates, reference_page_for


@contextmanager
def _open_page(
    path: Path,
    page_number: int,
) -> Iterator[tuple[pymupdf.Document, pymupdf.Page]]:
    doc = pymupdf.open(str(path))
    try:
        if page_number < 1 or page_number > doc.page_count:
            raise StageError(
                f"page {page_number} out of range 1..{doc.page_count} for {path.name}"
            )
        yield doc, doc[page_number - 1]
    finally:
        doc.close()


def _require_config(context: PipelineContext) -> Config:
    if context.config is None:
        raise StageError("this stage requires --config")
    return context.config


def _reference_page_number(config: Config, page_type: str | None) -> int:
    return reference_page_for(config, page_type)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _stage_page_type(
    context: PipelineContext,
    config: Config,
    page_number: int,
    page_type: str | None,
) -> str | None:
    if page_type is not None:
        return page_type
    mapped = config.recognition.page_map.get(page_number)
    if mapped is not None:
        return mapped
    templates = page_templates(config)
    if len(templates) == 1:
        # One template means one possible answer; running the recognition
        # cascade (and possible OCR) would only reproduce it.
        return templates[0].page_type
    with _open_page(context.input_path, page_number) as (input_doc, _page):
        # A declared sequence needs every page to decide repeats and
        # boundaries; otherwise observing the requested page is enough.
        numbers = (
            list(range(1, input_doc.page_count + 1))
            if config.recognition.sequence
            else [page_number]
        )
        outcome, _observed, _warnings = recognize_pages(config, input_doc, numbers)
    match = outcome.matches.get(page_number)
    return match.page_type if match is not None else None
