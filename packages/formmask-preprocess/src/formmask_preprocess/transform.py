"""Compose preprocessing steps into one page transform."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pymupdf

from formmask_core.config import PreprocessConfig
from formmask_core.render import (
    apply_page_geometry,
    page_has_text_layer,
    page_to_numpy,
    pt_to_px,
)
from formmask_core.schemas import DESKEW_MIN_DEG, PageTransform
from formmask_preprocess.crop import CropResult, analyze_crop
from formmask_preprocess.deskew import analyze_skew
from formmask_preprocess.imageops import rotate_about_center, rotate_quarter
from formmask_preprocess.orientation import OrientationResult, analyze_orientation
from formmask_preprocess.perspective import (
    PerspectiveResult,
    detect_page_quad,
    manual_perspective,
    warp_perspective_image,
)


@dataclass(frozen=True)
class DeskewResult:
    """How deskew was detected and whether it entered the transform."""

    mode: str = "off"
    angle_deg: float = 0.0
    applied_deg: float = 0.0
    confidence: float = 0.0
    method: str = "none"

    def to_manifest(self, page: int) -> dict[str, Any]:
        return {
            "page": page,
            "mode": self.mode,
            "angle_deg": round(self.angle_deg, 2),
        }


@dataclass
class PreprocessResult:
    """Detected normalization plus the composed page transform."""

    transform: PageTransform
    raster: bool
    orientation: OrientationResult
    crop: CropResult
    deskew: DeskewResult
    perspective: PerspectiveResult = field(default_factory=PerspectiveResult)
    warnings: list[str] = field(default_factory=list)

    @property
    def oriented_width(self) -> float | None:
        return self.transform.oriented_width

    @property
    def oriented_height(self) -> float | None:
        return self.transform.oriented_height


def preprocess_page(
    page: pymupdf.Page,
    options: PreprocessConfig,
    dpi: int = 150,
) -> PreprocessResult:
    """Detect orientation, perspective, crop and deskew for one target page.

    Detection never mutates the page.  Callers apply the returned transform
    with :func:`apply_transform_to_page` (text pages) or
    :func:`apply_transform_to_image` (raster pages).
    """
    warnings: list[str] = []
    raster = not page_has_text_layer(page)
    source_width = page.rect.width
    source_height = page.rect.height

    if options.auto_rotate:
        orientation = analyze_orientation(page)
    else:
        orientation = OrientationResult(method="off")
    if orientation.warning:
        warnings.append(orientation.warning)
    if orientation.rotation_deg in (90, 270):
        oriented_width, oriented_height = source_height, source_width
    else:
        oriented_width, oriented_height = source_width, source_height

    oriented_image = (
        rotate_quarter(page_to_numpy(page, dpi=dpi), orientation.rotation_deg)
        if raster
        else None
    )

    perspective = PerspectiveResult()
    if options.perspective or options.perspective_quad is not None:
        if not raster:
            perspective = PerspectiveResult(
                method="text-layer",
                warning=(
                    "perspective correction is skipped on text-layer pages; "
                    "the text frame is kept"
                ),
            )
        elif options.perspective_quad is not None:
            try:
                perspective = manual_perspective(options.perspective_quad)
            except ValueError as exc:
                perspective = PerspectiveResult(
                    method="manual",
                    warning=(
                        f"invalid perspective_quad: {exc}; "
                        "perspective left unchanged"
                    ),
                )
        else:
            perspective = detect_page_quad(oriented_image, dpi=dpi)
        if perspective.quad is not None and oriented_image is not None:
            oriented_image = warp_perspective_image(
                oriented_image,
                perspective.quad,
                oriented_width,
                oriented_height,
                dpi=dpi,
            )
    if perspective.warning:
        warnings.append(perspective.warning)

    if options.crop == "content":
        crop = analyze_crop(
            page,
            margin_pt=options.margin_pt,
            rotation_deg=orientation.rotation_deg,
            dpi=dpi,
            raster_image=oriented_image,
        )
    else:
        crop = CropResult(method="off")
    if crop.warning:
        warnings.append(crop.warning)

    if raster and oriented_image is not None:
        estimate = analyze_skew(oriented_image)
        detected = estimate.angle_deg
        if abs(detected) < DESKEW_MIN_DEG:
            deskew = DeskewResult(
                mode="off",
                angle_deg=detected,
                confidence=estimate.confidence,
                method=estimate.method,
            )
        elif options.deskew in ("straighten", "rotate-back"):
            deskew = DeskewResult(
                mode=options.deskew,
                angle_deg=detected,
                applied_deg=detected,
                confidence=estimate.confidence,
                method=estimate.method,
            )
        else:
            deskew = DeskewResult(
                mode="off",
                angle_deg=detected,
                confidence=estimate.confidence,
                method="disabled",
            )
    else:
        # Deskew stays off for text pages: applying it would require
        # rasterizing the page and destroying the text layer.
        deskew = DeskewResult(mode="off", method="text-layer")

    transform = PageTransform(
        rotation_deg=orientation.rotation_deg,
        crop_box=crop.box,
        deskew_deg=deskew.applied_deg,
        source_width=source_width,
        source_height=source_height,
        perspective_quad=perspective.quad,
    )
    return PreprocessResult(
        transform=transform,
        raster=raster,
        orientation=orientation,
        crop=crop,
        deskew=deskew,
        perspective=perspective,
        warnings=warnings,
    )


def normalize_page(page: pymupdf.Page, options: PreprocessConfig) -> PageTransform:
    """Return the page transform for the configured preprocessing options."""
    return preprocess_page(page, options).transform


def normalized_rect(transform: PageTransform) -> pymupdf.Rect:
    """Return the normalized page rectangle in points."""
    width = transform.normalized_width
    height = transform.normalized_height
    if width is None or height is None:
        raise ValueError("PageTransform has no page size")
    return pymupdf.Rect(0.0, 0.0, width, height)


def apply_transform_to_image(
    image: np.ndarray,
    transform: PageTransform,
    dpi: int = 150,
) -> np.ndarray:
    """Apply rotate -> perspective -> crop -> deskew to a rendered page raster."""
    if transform.is_identity:
        return image

    result = rotate_quarter(image, transform.rotation_deg)

    if transform.perspective_quad is not None:
        width = transform.oriented_width
        height = transform.oriented_height
        if width is None or height is None:
            raise ValueError(
                "PageTransform perspective mapping requires a page size"
            )
        result = warp_perspective_image(
            result,
            transform.perspective_quad,
            width,
            height,
            dpi=dpi,
        )

    if transform.crop_box is not None:
        height, width = result.shape[:2]
        x0 = int(round(pt_to_px(transform.crop_box[0], dpi)))
        y0 = int(round(pt_to_px(transform.crop_box[1], dpi)))
        x1 = int(round(pt_to_px(transform.crop_box[2], dpi)))
        y1 = int(round(pt_to_px(transform.crop_box[3], dpi)))
        x0 = max(0, min(width, x0))
        y0 = max(0, min(height, y0))
        x1 = max(x0, min(width, x1))
        y1 = max(y0, min(height, y1))
        if x1 > x0 and y1 > y0:
            result = result[y0:y1, x0:x1]

    if abs(transform.deskew_deg) >= DESKEW_MIN_DEG:
        result = rotate_about_center(result, transform.deskew_deg)

    return np.ascontiguousarray(result)


def apply_transform_to_page(page: pymupdf.Page, transform: PageTransform) -> None:
    """Apply orientation and crop to a text PDF page without flattening it.

    Deskew and perspective are intentionally not applied here: both would
    require rasterization.  Raster pages use :func:`apply_transform_to_image`.
    """
    apply_page_geometry(page, transform)


def rotate_back(image: np.ndarray, transform: PageTransform) -> np.ndarray:
    """Undo the transform's deskew while keeping crop/orientation applied."""
    if abs(transform.deskew_deg) < DESKEW_MIN_DEG:
        return image
    return rotate_about_center(image, -transform.deskew_deg)


__all__ = [
    "DeskewResult",
    "PreprocessResult",
    "apply_transform_to_image",
    "apply_transform_to_page",
    "normalize_page",
    "normalized_rect",
    "preprocess_page",
    "rotate_back",
]
