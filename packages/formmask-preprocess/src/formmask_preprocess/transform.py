"""Compose preprocessing steps into one page transform."""

from __future__ import annotations

import pymupdf

from formmask_core.config import PreprocessConfig
from formmask_core.schemas import PageTransform
from formmask_preprocess.identity import IdentityPreprocessor


def normalize_page(page: pymupdf.Page, options: PreprocessConfig) -> PageTransform:
    """Return the page transform for the configured preprocessing options.

    The scaffold uses the identity preprocessor. As orientation, crop and
    deskew detection land, this function will compose them in that order.
    """
    return IdentityPreprocessor().normalize(page, options)
