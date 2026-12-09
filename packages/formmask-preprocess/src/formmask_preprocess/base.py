"""Protocol for page preprocessing implementations."""

from __future__ import annotations

from typing import Protocol

import pymupdf

from formmask_core.config import PreprocessConfig
from formmask_core.schemas import PageTransform


class Preprocessor(Protocol):
    def normalize(
        self,
        page: pymupdf.Page,
        options: PreprocessConfig,
    ) -> PageTransform: ...
