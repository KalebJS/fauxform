"""Core configuration, PDF rendering, caching and manifest primitives."""

from __future__ import annotations

from formmask_core.cache import cache_dir, ensure_cache, file_digest
from formmask_core.config import (
    GENERATORS,
    KINDS,
    AnchorConfig,
    Config,
    FieldConfig,
    PreprocessConfig,
    RecognitionConfig,
    RecognitionRule,
    SequenceEntry,
    load_config,
    save_config,
)
from formmask_core.manifest import write_manifest
from formmask_core.render import (
    numpy_to_pil,
    page_rect_in_points,
    page_to_numpy,
    pdf_to_image_pdf,
    pixmap_to_numpy,
    pt_to_px,
    px_to_pt,
)
from formmask_core.schemas import PageMatch, PageTemplate, PageTransform, PiiCandidate
from formmask_core.stages import (
    Artifact,
    PipelineContext,
    StageError,
    StageNotImplemented,
    StageResult,
)

__version__ = "0.2.0"

__all__ = [
    "GENERATORS",
    "KINDS",
    "AnchorConfig",
    "Artifact",
    "Config",
    "FieldConfig",
    "PageMatch",
    "PageTemplate",
    "PageTransform",
    "PipelineContext",
    "PiiCandidate",
    "PreprocessConfig",
    "RecognitionConfig",
    "RecognitionRule",
    "SequenceEntry",
    "StageError",
    "StageNotImplemented",
    "StageResult",
    "__version__",
    "cache_dir",
    "ensure_cache",
    "file_digest",
    "load_config",
    "numpy_to_pil",
    "page_rect_in_points",
    "page_to_numpy",
    "pdf_to_image_pdf",
    "pixmap_to_numpy",
    "pt_to_px",
    "px_to_pt",
    "save_config",
    "write_manifest",
]
