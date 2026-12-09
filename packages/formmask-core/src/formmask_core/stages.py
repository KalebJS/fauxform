"""Common stage envelopes shared by the CLI, API, tests and UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from formmask_core.config import Config


class StageError(RuntimeError):
    """Base class for stage-level failures."""


class StageNotImplemented(StageError):
    """Raised by a scaffolded stage whose algorithm has not landed yet."""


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

    def resolve_page(self, default: int = 1) -> int:
        return self.page if self.page is not None else default
