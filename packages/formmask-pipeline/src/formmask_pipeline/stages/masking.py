"""Single-page mask and run-verification stages."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from formmask_core import PipelineContext, StageResult
from formmask_pipeline.document_stages import mask_page_stage, verify_stage


def stage_mask(context: PipelineContext, **options: Any) -> StageResult:
    return mask_page_stage(context, page_type=options.get("page_type"))


def stage_verify(context: PipelineContext, **options: Any) -> StageResult:
    output = options.get("output")
    return verify_stage(
        context,
        output_path=Path(output) if output else None,
        page_numbers=options.get("page_numbers"),
    )
