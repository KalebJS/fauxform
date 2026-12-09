"""Shared helpers for built-in pipeline stages."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pymupdf

from formmask_core import Config, PipelineContext, StageError
from formmask_pipeline.observe import recognize_path
from formmask_pipeline.routing import reference_page_for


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
    outcome = recognize_path(config, context.input_path)
    match = outcome.matches.get(page_number)
    return match.page_type if match is not None else None
