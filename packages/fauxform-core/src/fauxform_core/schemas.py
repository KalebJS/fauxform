"""Shared data contracts for page-level pipeline stages."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from fauxform_core.perspective import (
    invert_homography,
    map_homography,
    order_quad,
    perspective_matrix,
)

DESKEW_MIN_DEG = 0.15


@dataclass(frozen=True)
class PageTemplate:
    """A reusable reference page type."""

    page_type: str
    reference_page: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_type": self.page_type,
            "reference_page": self.reference_page,
        }


@dataclass(frozen=True)
class PageTransform:
    """Geometry change applied while normalizing a page.

    Composition order is **rotate -> perspective -> crop -> deskew**:

    * ``rotation_deg`` is an extra clockwise quarter-turn (0/90/180/270)
      applied to the source *displayed* page, on top of any PDF ``/Rotate``
      already reflected in ``page.rect``.
    * ``perspective_quad`` is four ``(x, y)`` corners in PDF points in the
      oriented (post-rotation) frame, ordered top-left, top-right,
      bottom-right, bottom-left.  It maps that quad to the full oriented
      page rectangle; text-layer pages never carry one.
    * ``crop_box`` is ``[x0, y0, x1, y1]`` in the perspective-corrected frame,
      in PDF points.
    * ``deskew_deg`` is the corrective OpenCV angle about the cropped page
      centre.  Positive values rotate counter-clockwise, matching
      ``registration.angle_deg`` and the raster deskew path.

    ``map_point``/``map_box`` map source displayed-page coordinates to the
    normalized page.  ``unmap_point``/``unmap_box`` go the other way and are
    used by previews that need to crop the original input PDF.
    """

    rotation_deg: int = 0
    crop_box: tuple[float, float, float, float] | None = None
    deskew_deg: float = 0.0
    source_width: float | None = None
    source_height: float | None = None
    perspective_quad: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        rotation = int(round(self.rotation_deg))
        if rotation % 90:
            raise ValueError(f"rotation_deg must be a multiple of 90, got {self.rotation_deg!r}")
        object.__setattr__(self, "rotation_deg", rotation % 360)
        object.__setattr__(self, "deskew_deg", float(self.deskew_deg))
        if not math.isfinite(self.deskew_deg):
            raise ValueError(f"deskew_deg must be finite, got {self.deskew_deg!r}")
        if self.perspective_quad is not None:
            object.__setattr__(
                self,
                "perspective_quad",
                order_quad(self.perspective_quad),
            )
        if self.crop_box is not None:
            if len(self.crop_box) != 4:
                raise ValueError(f"crop_box must have 4 values, got {self.crop_box!r}")
            x0, y0, x1, y1 = (float(value) for value in self.crop_box)
            if x1 <= x0 or y1 <= y0:
                raise ValueError(f"crop_box must have positive width/height, got {self.crop_box!r}")
            object.__setattr__(self, "crop_box", (x0, y0, x1, y1))
        for name in ("source_width", "source_height"):
            value = getattr(self, name)
            if value is None:
                continue
            value = float(value)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive, got {value!r}")
            object.__setattr__(self, name, value)

    @property
    def is_identity(self) -> bool:
        return (
            self.rotation_deg == 0
            and self.crop_box is None
            and self.perspective_quad is None
            and abs(self.deskew_deg) < 1e-9
        )

    @property
    def oriented_width(self) -> float | None:
        if self.source_width is None:
            return None
        if self.source_height is None:
            return self.source_width
        if self.rotation_deg in (90, 270):
            return self.source_height
        return self.source_width

    @property
    def oriented_height(self) -> float | None:
        if self.source_height is None:
            return None
        if self.source_width is None:
            return self.source_height
        if self.rotation_deg in (90, 270):
            return self.source_width
        return self.source_height

    @property
    def normalized_width(self) -> float | None:
        if self.crop_box is not None:
            return self.crop_box[2] - self.crop_box[0]
        return self.oriented_width

    @property
    def normalized_height(self) -> float | None:
        if self.crop_box is not None:
            return self.crop_box[3] - self.crop_box[1]
        return self.oriented_height

    def _require_source_size(self) -> tuple[float, float]:
        if self.source_width is None or self.source_height is None:
            raise ValueError("PageTransform rotation mapping requires source_width/source_height")
        return self.source_width, self.source_height

    def _rotation_point(self, x: float, y: float) -> tuple[float, float]:
        width, height = self._require_source_size()
        if self.rotation_deg == 0:
            return float(x), float(y)
        if self.rotation_deg == 90:
            return height - y, x
        if self.rotation_deg == 180:
            return width - x, height - y
        return y, width - x

    def _unrotation_point(self, x: float, y: float) -> tuple[float, float]:
        width, height = self._require_source_size()
        if self.rotation_deg == 0:
            return float(x), float(y)
        if self.rotation_deg == 90:
            return y, height - x
        if self.rotation_deg == 180:
            return width - x, height - y
        return width - y, x

    def _deskew_point(
        self,
        x: float,
        y: float,
        angle_deg: float,
    ) -> tuple[float, float]:
        width = self.normalized_width
        height = self.normalized_height
        if width is None or height is None:
            raise ValueError("PageTransform deskew mapping requires a page size")
        cx, cy = width / 2.0, height / 2.0
        radians = math.radians(angle_deg)
        cos_a, sin_a = math.cos(radians), math.sin(radians)
        dx, dy = x - cx, y - cy
        return (
            cx + cos_a * dx + sin_a * dy,
            cy - sin_a * dx + cos_a * dy,
        )

    def _perspective_homography(self) -> np.ndarray:
        width = self.oriented_width
        height = self.oriented_height
        if self.perspective_quad is None or width is None or height is None:
            raise ValueError(
                "PageTransform perspective mapping requires a quad and page size"
            )
        return perspective_matrix(self.perspective_quad, width, height)

    def map_point(self, x: float, y: float) -> tuple[float, float]:
        if self.is_identity:
            return float(x), float(y)
        rx, ry = self._rotation_point(float(x), float(y))
        if self.perspective_quad is not None:
            rx, ry = map_homography(self._perspective_homography(), rx, ry)
        if self.crop_box is not None:
            rx -= self.crop_box[0]
            ry -= self.crop_box[1]
        if abs(self.deskew_deg) >= 1e-9:
            rx, ry = self._deskew_point(rx, ry, self.deskew_deg)
        return float(rx), float(ry)

    def unmap_point(self, x: float, y: float) -> tuple[float, float]:
        if self.is_identity:
            return float(x), float(y)
        rx, ry = float(x), float(y)
        if abs(self.deskew_deg) >= 1e-9:
            rx, ry = self._deskew_point(rx, ry, -self.deskew_deg)
        if self.crop_box is not None:
            rx += self.crop_box[0]
            ry += self.crop_box[1]
        if self.perspective_quad is not None:
            rx, ry = map_homography(
                invert_homography(self._perspective_homography()),
                rx,
                ry,
            )
        return self._unrotation_point(rx, ry)

    def map_box(self, box: list[float] | tuple[float, ...]) -> list[float]:
        if self.is_identity:
            return [float(value) for value in box]
        if len(box) != 4:
            raise ValueError(f"box must have 4 values, got {box!r}")
        x0, y0, x1, y1 = (float(value) for value in box)
        corners = [
            self.map_point(x0, y0),
            self.map_point(x1, y0),
            self.map_point(x1, y1),
            self.map_point(x0, y1),
        ]
        xs = [point[0] for point in corners]
        ys = [point[1] for point in corners]
        return [min(xs), min(ys), max(xs), max(ys)]

    def unmap_box(self, box: list[float] | tuple[float, ...]) -> list[float]:
        if self.is_identity:
            return [float(value) for value in box]
        if len(box) != 4:
            raise ValueError(f"box must have 4 values, got {box!r}")
        x0, y0, x1, y1 = (float(value) for value in box)
        corners = [
            self.unmap_point(x0, y0),
            self.unmap_point(x1, y0),
            self.unmap_point(x1, y1),
            self.unmap_point(x0, y1),
        ]
        xs = [point[0] for point in corners]
        ys = [point[1] for point in corners]
        return [min(xs), min(ys), max(xs), max(ys)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotation_deg": self.rotation_deg,
            "crop_box": list(self.crop_box) if self.crop_box is not None else None,
            "deskew_deg": self.deskew_deg,
            "source_width": self.source_width,
            "source_height": self.source_height,
            "normalized_width": self.normalized_width,
            "normalized_height": self.normalized_height,
            "perspective_quad": (
                list(self.perspective_quad)
                if self.perspective_quad is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> PageTransform:
        """Build a transform from a manifest mapping, ignoring extra keys."""
        if not isinstance(raw, dict):
            return cls()
        crop = raw.get("crop_box")
        quad = raw.get("perspective_quad")
        return cls(
            rotation_deg=int(raw.get("rotation_deg", 0) or 0),
            crop_box=tuple(float(value) for value in crop) if crop is not None else None,
            deskew_deg=float(raw.get("deskew_deg", 0.0) or 0.0),
            source_width=(
                float(raw["source_width"]) if raw.get("source_width") is not None else None
            ),
            source_height=(
                float(raw["source_height"]) if raw.get("source_height") is not None else None
            ),
            perspective_quad=(
                tuple(float(value) for value in quad) if quad is not None else None
            ),
        )


@dataclass
class PageMatch:
    """Result of assigning a page type to a target page."""

    page: int
    page_type: str | None
    confidence: float = 0.0
    method: str = "unknown"
    candidates: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text_source: str | None = None
    ocr_engine: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_type": self.page_type,
            "confidence": self.confidence,
            "method": self.method,
            "candidates": self.candidates,
            "warnings": self.warnings,
            "text_source": self.text_source,
            "ocr_engine": self.ocr_engine,
        }


@dataclass
class PiiCandidate:
    """A reviewable PII detection that can become a field.

    Boxes use PDF points.  ``box``/``box_source`` are in the raw input page
    frame, ``box_target`` is in the normalized target frame and ``box_ref`` is
    in reference-page points.  A candidate is only field-ready when
    ``box_ref`` is populated, which requires detection with a loaded config.
    """

    page: int
    text: str
    pii_type: str
    confidence: float
    box: list[float] = field(default_factory=list)
    page_type: str | None = None
    source: str = "regex"
    box_target: list[float] = field(default_factory=list)
    box_source: list[float] = field(default_factory=list)
    box_ref: list[float] = field(default_factory=list)
    scan_source: str = "target"
    label: str = ""
    entity_key: str | None = None
    entity_label: str | None = None
    entity_kind: str | None = None
    entity_role: str | None = None
    entity_confidence: float | None = None
    entity_reasons: list[str] = field(default_factory=list)
    field_kind: str | None = None
    generator_type: str | None = None

    def __post_init__(self) -> None:
        if self.scan_source not in ("reference", "target"):
            raise ValueError(
                "scan_source must be reference or target, "
                f"got {self.scan_source!r}"
            )
        if not self.box_source and self.box:
            self.box_source = [float(value) for value in self.box]
        if not self.box and self.box_source:
            self.box = [float(value) for value in self.box_source]

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_type": self.page_type,
            "text": self.text,
            "pii_type": self.pii_type,
            "confidence": self.confidence,
            "box": self.box,
            "box_target": self.box_target,
            "box_source": self.box_source,
            "box_ref": self.box_ref,
            "source": self.source,
            "scan_source": self.scan_source,
            "label": self.label,
            "entity_key": self.entity_key,
            "entity_label": self.entity_label,
            "entity_kind": self.entity_kind,
            "entity_role": self.entity_role,
            "entity_confidence": self.entity_confidence,
            "entity_reasons": list(self.entity_reasons),
            "field_kind": self.field_kind,
            "generator_type": self.generator_type,
        }
