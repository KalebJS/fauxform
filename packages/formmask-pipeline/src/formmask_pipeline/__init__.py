"""Batch pipeline orchestration, stage registry and review artifacts."""

from __future__ import annotations

from formmask_core import PipelineContext, StageResult
from formmask_pipeline.context import build_context
from formmask_pipeline.document import (
    DocumentPipeline,
    DocumentResult,
    PageOutcome,
)
from formmask_pipeline.document_stages import mask_page_stage, verify_stage
from formmask_pipeline.dynamic import (
    FALLBACK_PAGE_TYPE,
    ParsePlan,
    apply_dynamic_parse,
    build_detected_field,
    plan_for_page,
)
from formmask_pipeline.eval import aggregate_manifests, aggregate_stage_reports
from formmask_pipeline.observe import (
    ObservedPage,
    build_layout_scorer,
    observe_page,
    page_heading,
    recognize_path,
    reobserve_with_policy,
)
from formmask_pipeline.pii import (
    accept_candidates,
    candidate_to_field,
    detect_candidates_union,
    target_box_to_reference,
)
from formmask_pipeline.prepare import PreparedPage, prepare_page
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
    "STAGES",
    "DocumentPipeline",
    "DocumentResult",
    "FALLBACK_PAGE_TYPE",
    "ObservedPage",
    "PageOutcome",
    "ParsePlan",
    "PipelineContext",
    "PreparedPage",
    "StageResult",
    "accept_candidates",
    "aggregate_manifests",
    "aggregate_stage_reports",
    "apply_dynamic_parse",
    "build_context",
    "build_detected_field",
    "build_layout_scorer",
    "candidate_to_field",
    "describe_stages",
    "detect_candidates_union",
    "fields_for_target_page",
    "generate_review",
    "mask_page_stage",
    "observe_page",
    "open_reference",
    "page_heading",
    "page_templates",
    "plan_for_page",
    "prepare_page",
    "recognize_path",
    "reference_page_for",
    "reference_page_for_field",
    "reobserve_with_policy",
    "resolve_inputs",
    "run_batch",
    "run_stage",
    "target_box_to_reference",
    "verify_stage",
]
