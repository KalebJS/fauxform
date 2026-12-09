"""Identity preprocessing used by the current single-pass pipeline."""

from __future__ import annotations

import pymupdf

from formmask_core.config import PreprocessConfig
from formmask_core.schemas import PageTransform


class IdentityPreprocessor:
    """Return an identity transform without touching page geometry."""

    def normalize(
        self,
        page: pymupdf.Page,
        options: PreprocessConfig,
    ) -> PageTransform:
        rect = page.rect
        return PageTransform(source_width=rect.width, source_height=rect.height)
