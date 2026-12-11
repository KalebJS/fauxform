"""Native text extraction and optional OCR adapters."""

from __future__ import annotations

from formmask_ocr.base import OcrEngine
from formmask_ocr.engine import (
    ENGINES,
    MODES,
    MissingDependency,
    OcrExtraction,
    available_engines,
    clear_engine_cache,
    extract_text,
    get_engine,
)
from formmask_ocr.native import NativeTextEngine
from formmask_ocr.types import OcrLine, OcrPage, OcrWord

__all__ = [
    "ENGINES",
    "MODES",
    "MissingDependency",
    "NativeTextEngine",
    "OcrEngine",
    "OcrExtraction",
    "OcrLine",
    "OcrPage",
    "OcrWord",
    "available_engines",
    "clear_engine_cache",
    "extract_text",
    "get_engine",
]
