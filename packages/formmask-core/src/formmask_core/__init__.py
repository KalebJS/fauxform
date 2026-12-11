"""Core configuration, PDF rendering and manifest primitives."""

from __future__ import annotations

from formmask_core.config import (
    GENERATORS,
    KINDS,
    AnchorConfig,
    Config,
    FieldConfig,
    ParseFallback,
    ParsePolicy,
    PiiConfig,
    PreprocessConfig,
    RecognitionConfig,
    RecognitionRule,
    SequenceEntry,
    load_config,
    save_config,
)
from formmask_core.manifest import read_manifest, write_manifest
from formmask_core.perspective import order_quad
from formmask_core.render import (
    IMAGE_BACKED_MIN_COVERAGE,
    apply_page_geometry,
    box_image_overlap,
    box_intersects_image,
    page_has_text_layer,
    page_image_coverage,
    page_is_image_backed,
    page_to_numpy,
    pixmap_to_numpy,
    pt_to_px,
    px_to_pt,
)
from formmask_core.scaffold import build_config_scaffold
from formmask_core.schemas import (
    DESKEW_MIN_DEG,
    PageMatch,
    PageTemplate,
    PageTransform,
    PiiCandidate,
)
from formmask_core.stages import (
    Artifact,
    PipelineContext,
    StageError,
    StageResult,
)

__version__ = "0.2.0"

__all__ = [
    "DESKEW_MIN_DEG",
    "GENERATORS",
    "IMAGE_BACKED_MIN_COVERAGE",
    "KINDS",
    "AnchorConfig",
    "Artifact",
    "Config",
    "FieldConfig",
    "PageMatch",
    "PageTemplate",
    "PageTransform",
    "ParseFallback",
    "ParsePolicy",
    "PipelineContext",
    "PiiCandidate",
    "PiiConfig",
    "PreprocessConfig",
    "RecognitionConfig",
    "RecognitionRule",
    "SequenceEntry",
    "StageError",
    "StageResult",
    "__version__",
    "apply_page_geometry",
    "box_image_overlap",
    "box_intersects_image",
    "build_config_scaffold",
    "load_config",
    "order_quad",
    "page_has_text_layer",
    "page_image_coverage",
    "page_is_image_backed",
    "page_to_numpy",
    "pixmap_to_numpy",
    "pt_to_px",
    "px_to_pt",
    "save_config",
    "read_manifest",
    "write_manifest",
]
