"""Page normalization stage interfaces and scaffolding."""

from __future__ import annotations

from formmask_preprocess.base import Preprocessor
from formmask_preprocess.crop import detect_content_box
from formmask_preprocess.deskew import estimate_skew
from formmask_preprocess.identity import IdentityPreprocessor
from formmask_preprocess.orientation import detect_orientation
from formmask_preprocess.transform import normalize_page

__all__ = [
    "IdentityPreprocessor",
    "Preprocessor",
    "detect_content_box",
    "detect_orientation",
    "estimate_skew",
    "normalize_page",
]
