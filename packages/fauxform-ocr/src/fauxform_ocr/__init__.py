"""Native text extraction and optional OCR adapters."""

from __future__ import annotations

from fauxform_ocr.base import OcrEngine
from fauxform_ocr.engine import (
    ENGINES,
    MODES,
    MissingDependency,
    OcrExtraction,
    available_engines,
    clear_engine_cache,
    extract_text,
    get_engine,
)
from fauxform_ocr.native import NativeTextEngine
from fauxform_ocr.types import OcrLine, OcrPage, OcrWord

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
