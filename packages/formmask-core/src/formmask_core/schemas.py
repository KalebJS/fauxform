"""Shared data contracts for page-level pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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

    Coordinates are PDF points unless a consumer documents otherwise.  The
    mapping helpers are intentionally left for the preprocess implementation;
    identity transforms are valid today and are used by the scaffold.
    """

    rotation_deg: int = 0
    crop_box: tuple[float, float, float, float] | None = None
    deskew_deg: float = 0.0
    source_width: float | None = None
    source_height: float | None = None

    @property
    def is_identity(self) -> bool:
        return (
            self.rotation_deg == 0
            and self.crop_box is None
            and abs(self.deskew_deg) < 1e-9
        )

    def map_point(self, x: float, y: float) -> tuple[float, float]:
        if self.is_identity:
            return float(x), float(y)
        raise NotImplementedError("non-identity PageTransform mapping lands with preprocess")

    def map_box(self, box: list[float]) -> list[float]:
        if self.is_identity:
            return [float(value) for value in box]
        raise NotImplementedError("non-identity PageTransform mapping lands with preprocess")

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotation_deg": self.rotation_deg,
            "crop_box": list(self.crop_box) if self.crop_box is not None else None,
            "deskew_deg": self.deskew_deg,
            "source_width": self.source_width,
            "source_height": self.source_height,
        }


@dataclass
class PageMatch:
    """Result of assigning a page type to a target page."""

    page: int
    page_type: str | None
    confidence: float = 0.0
    method: str = "unknown"
    candidates: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_type": self.page_type,
            "confidence": self.confidence,
            "method": self.method,
            "candidates": self.candidates,
            "warnings": self.warnings,
        }


@dataclass
class PiiCandidate:
    """A reviewable PII detection that can become a field."""

    page: int
    text: str
    pii_type: str
    confidence: float
    box: list[float] = field(default_factory=list)
    page_type: str | None = None
    source: str = "regex"

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_type": self.page_type,
            "text": self.text,
            "pii_type": self.pii_type,
            "confidence": self.confidence,
            "box": self.box,
            "source": self.source,
        }
