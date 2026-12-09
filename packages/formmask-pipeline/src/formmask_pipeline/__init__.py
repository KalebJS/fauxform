"""Batch pipeline orchestration, stage registry and review artifacts."""

from __future__ import annotations

from formmask_core import PipelineContext, StageResult
from formmask_pipeline.context import build_context
from formmask_pipeline.document import (
    PLANNED_STAGE_ORDER,
    DocumentPipeline,
    DocumentResult,
    PageOutcome,
    PreparedPage,
    mask_page_stage,
    prepare_page,
    verify_stage,
)
from formmask_pipeline.eval import aggregate_stage_reports, evaluate_stage
from formmask_pipeline.registry import STAGES, describe_stages, run_stage
from formmask_pipeline.review import generate_review
from formmask_pipeline.routing import (
    fields_for_target_page,
    page_templates,
    reference_page_for,
    reference_page_for_field,
)
from formmask_pipeline.runner import open_reference, resolve_inputs, run_batch

__all__ = [
    "PLANNED_STAGE_ORDER",
    "STAGES",
    "DocumentPipeline",
    "DocumentResult",
    "PageOutcome",
    "PipelineContext",
    "PreparedPage",
    "StageResult",
    "aggregate_stage_reports",
    "build_context",
    "describe_stages",
    "evaluate_stage",
    "fields_for_target_page",
    "generate_review",
    "mask_page_stage",
    "open_reference",
    "page_templates",
    "prepare_page",
    "reference_page_for",
    "reference_page_for_field",
    "resolve_inputs",
    "run_batch",
    "run_stage",
    "verify_stage",
]
