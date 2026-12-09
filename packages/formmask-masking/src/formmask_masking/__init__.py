"""Text-layer and raster masking engine."""

from __future__ import annotations

from formmask_masking.engine import (
    DESKEW_MIN_DEG,
    MaskedDocument,
    PageJob,
    PageMaskResult,
    ResolvedField,
    VerifyReport,
    mask_document,
    mask_page,
    process_document,
    process_field,
    process_field_text_layer,
    resolve_field_box,
    verify_document,
    verify_output,
)

__all__ = [
    "DESKEW_MIN_DEG",
    "MaskedDocument",
    "PageJob",
    "PageMaskResult",
    "ResolvedField",
    "VerifyReport",
    "mask_document",
    "mask_page",
    "process_document",
    "process_field",
    "process_field_text_layer",
    "resolve_field_box",
    "verify_document",
    "verify_output",
]
