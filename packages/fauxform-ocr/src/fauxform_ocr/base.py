"""Protocol for OCR engines."""

from __future__ import annotations

from typing import Protocol

import pymupdf

from fauxform_ocr.types import OcrPage


class OcrEngine(Protocol):
    name: str

    def extract(
        self,
        page: pymupdf.Page,
        *,
        image: object | None = None,
        dpi: int = 300,
    ) -> OcrPage: ...
