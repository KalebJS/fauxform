"""Common stage envelopes shared by the CLI, API, tests and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from formmask_core.config import Config


class StageError(RuntimeError):
    """Base class for stage-level failures."""


@dataclass
class Artifact:
    """A file produced by a stage and safe for the caller to inspect."""

    name: str
    path: Path
    media_type: str = "application/octet-stream"

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "path": str(self.path),
            "media_type": self.media_type,
        }


@dataclass
class StageResult:
    """Uniform result envelope for every pipeline stage."""

    stage: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    elapsed_s: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "ok": self.ok,
            "data": self.data,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "elapsed_s": self.elapsed_s,
            "error": self.error,
        }


@dataclass
class PipelineContext:
    """Explicit inputs for a single stage run."""

    input_path: Path
    out_dir: Path
    config: Config | None = None
    config_dir: Path | None = None
    seed: int | str = 1
    debug_dir: Path | None = None
    page: int | None = None
    output_stem: str | None = None
    allow_unrecognized: bool = False
    require_registration: bool = False
    require_page_types: bool = False

    def resolve_page(self, default: int = 1) -> int:
        page = self.page if self.page is not None else default
        try:
            doc = pymupdf.open(str(self.input_path))
        except Exception as exc:  # noqa: BLE001 - report a stage-level input error
            raise StageError(f"cannot open input {self.input_path}: {exc}") from exc
        try:
            page_count = doc.page_count
        finally:
            doc.close()
        if page < 1 or page > page_count:
            raise StageError(
                f"page {page} out of range 1..{page_count} for {self.input_path.name}"
            )
        return page
