"""OCR adapter scaffolding."""

from __future__ import annotations

from formmask_ocr.base import OcrEngine
from formmask_ocr.engine import MissingDependency, get_engine
from formmask_ocr.native import NativeTextEngine
from formmask_ocr.types import OcrLine, OcrPage, OcrWord

__all__ = [
    "MissingDependency",
    "NativeTextEngine",
    "OcrEngine",
    "OcrLine",
    "OcrPage",
    "OcrWord",
    "get_engine",
]
