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
    process_field,
    process_field_text_layer,
    resolve_field_box,
    verify_document,
)
from formmask_masking.verify import STRUCTURAL_STATUSES

__all__ = [
    "STRUCTURAL_STATUSES",
    "DESKEW_MIN_DEG",
    "MaskedDocument",
    "PageJob",
    "PageMaskResult",
    "ResolvedField",
    "VerifyReport",
    "mask_document",
    "mask_page",
    "process_field",
    "process_field_text_layer",
    "resolve_field_box",
    "verify_document",
]
