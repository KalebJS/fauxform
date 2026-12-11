"""Masking data structures shared by the engine and verification."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from PIL import Image

from formmask_core import PageTransform
from formmask_core.config import FieldConfig
from formmask_registration import Registration


@dataclass
class ResolvedField:
    """A field plus the target-page box estimated for it.

    ``status`` is set when the field could not be located (``not-located`` for
    an absolute box, ``anchor-missing`` when its anchor search failed); ``box``
    is then empty and no masking happens.  The field must still reach the
    manifest and verification so a missing field cannot silently pass.
    """

    field: FieldConfig
    box: list[float]
    anchor_score: float | None = None
    page_type: str | None = None
    reference_page: int | None = None
    box_source: list[float] | None = None
    status: str | None = None
    font_size_pt: float | None = None
    """Replacement font size in normalized-target points, from the reference text layer."""
    baseline_pt: float | None = None
    """Replacement baseline in normalized-target points, from the reference text layer."""
    text_source: str | None = None
    """Where ``font_size_pt``/``baseline_pt`` came from (``reference`` or ``ink``)."""


@dataclass
class PageJob:
    """One page's masking work, prepared by the document orchestrator."""

    page_index: int
    fields: list[ResolvedField]
    registration: Registration | None = None
    page_type: str | None = None
    reference_page: int | None = None
    transform: PageTransform | None = None
    deskew: dict[str, Any] | None = None
    expected_fields: list[str] | None = None


@dataclass
class PageMaskResult:
    """Masking output for a single page."""

    page: int
    page_type: str | None = None
    reference_page: int | None = None
    fields: list[dict[str, Any]] = dc_field(default_factory=list)
    deskew: dict[str, Any] | None = None
    image: Image.Image | None = None
    raster: bool = False
    transform: PageTransform | None = None
    page_size: tuple[float, float] | None = None
    links: list[dict[str, Any]] = dc_field(default_factory=list)
    warnings: list[str] = dc_field(default_factory=list)


@dataclass
class MaskedDocument:
    """All page-level masking output for one input document."""

    fields: list[dict[str, Any]] = dc_field(default_factory=list)
    page_results: dict[int, PageMaskResult] = dc_field(default_factory=dict)
    deskew: list[dict[str, Any]] = dc_field(default_factory=list)
    warnings: list[str] = dc_field(default_factory=list)
    sanitize: dict[str, Any] = dc_field(default_factory=dict)


@dataclass
class VerifyReport:
    """Document-level and per-page verification output."""

    ok: bool = True
    summary: dict[str, Any] = dc_field(default_factory=dict)
    pages: dict[int, dict[str, Any]] = dc_field(default_factory=dict)
    warnings: list[str] = dc_field(default_factory=list)
    errors: list[str] = dc_field(default_factory=list)


__all__ = [
    "MaskedDocument",
    "PageJob",
    "PageMaskResult",
    "ResolvedField",
    "VerifyReport",
]
