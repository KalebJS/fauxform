"""OCR engine selection with lazy optional imports."""

from __future__ import annotations

from formmask_ocr.base import OcrEngine
from formmask_ocr.native import NativeTextEngine


class MissingDependency(RuntimeError):
    """Raised when an optional OCR extra is not installed."""


def get_engine(kind: str = "auto") -> OcrEngine:
    """Return an OCR engine.

    ``auto``/``native`` uses the PDF text layer. ``tesseract`` and ``rapidocr``
    are placeholders until their adapters land; they fail with a clear message
    rather than silently returning empty text.
    """
    if kind in ("auto", "native", "never"):
        return NativeTextEngine()
    if kind in ("tesseract", "rapidocr"):
        raise MissingDependency(
            f"OCR engine {kind!r} is scaffolded but not implemented yet; "
            f"install the formmask-ocr[{kind}] extra when it lands"
        )
    raise ValueError(f"Unknown OCR engine {kind!r}")
