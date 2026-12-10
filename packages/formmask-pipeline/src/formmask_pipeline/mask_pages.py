"""Shared prepared-page to masked-document helper."""

from __future__ import annotations

from pathlib import Path

from formmask_core import Config
from formmask_generators import ValueCache
from formmask_masking import MaskedDocument, PageJob, mask_document
from formmask_pipeline.prepare import PreparedPage


def mask_prepared_pages(
    input_path: Path,
    output_path: Path,
    config: Config,
    pages: list[PreparedPage],
    cache: ValueCache,
) -> MaskedDocument:
    """Build page jobs from prepared pages and apply the masking engine."""
    jobs = [
        PageJob(
            page_index=page.page - 1,
            fields=page.fields,
            registration=page.registration,
            page_type=page.match.page_type,
            reference_page=page.reference_page,
            transform=page.transform,
            deskew=page.deskew,
            expected_fields=[item.field.name for item in page.fields],
        )
        for page in pages
    ]
    return mask_document(input_path, output_path, config, jobs, cache)


__all__ = ["mask_prepared_pages"]
