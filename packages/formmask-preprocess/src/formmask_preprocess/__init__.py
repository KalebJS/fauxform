"""Page normalization: orientation, content crop, deskew and transforms."""

from __future__ import annotations

from formmask_preprocess.crop import CropResult, analyze_crop, detect_content_box
from formmask_preprocess.deskew import DeskewEstimate, analyze_skew, estimate_skew
from formmask_preprocess.imageops import rotate_about_center, rotate_quarter
from formmask_preprocess.orientation import (
    OrientationResult,
    analyze_orientation,
    detect_orientation,
)
from formmask_preprocess.perspective import (
    PerspectiveResult,
    detect_page_quad,
    manual_perspective,
    warp_perspective_image,
)
from formmask_preprocess.transform import (
    DeskewResult,
    PreprocessResult,
    apply_transform_to_image,
    apply_transform_to_page,
    normalize_page,
    normalized_rect,
    preprocess_page,
    rotate_back,
)

__all__ = [
    "CropResult",
    "DeskewEstimate",
    "DeskewResult",
    "OrientationResult",
    "PerspectiveResult",
    "PreprocessResult",
    "analyze_crop",
    "analyze_orientation",
    "analyze_skew",
    "apply_transform_to_image",
    "apply_transform_to_page",
    "detect_content_box",
    "detect_orientation",
    "detect_page_quad",
    "estimate_skew",
    "manual_perspective",
    "normalize_page",
    "normalized_rect",
    "preprocess_page",
    "rotate_about_center",
    "rotate_back",
    "rotate_quarter",
    "warp_perspective_image",
]
