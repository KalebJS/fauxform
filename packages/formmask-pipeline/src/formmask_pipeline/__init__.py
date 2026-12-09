"""Batch pipeline orchestration, stage registry and review artifacts."""

from __future__ import annotations

from formmask_core import PipelineContext, StageResult
from formmask_pipeline.context import build_context
from formmask_pipeline.document import (
    DocumentPipeline,
    DocumentResult,
    ObservedPage,
    PageOutcome,
    PreparedPage,
    build_layout_scorer,
    mask_page_stage,
    observe_page,
    prepare_page,
    recognize_path,
    verify_stage,
)
from formmask_pipeline.eval import (
    FieldLabel,
    PageLabel,
    aggregate_manifests,
    aggregate_stage_reports,
    load_page_labels,
    score_fields,
    score_labels,
    score_page_types,
)
from formmask_pipeline.pii import accept_candidates, candidate_to_field, target_box_to_reference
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
    "FieldLabel",
    "ObservedPage",
    "PageLabel",
    "PageOutcome",
    "PipelineContext",
    "PreparedPage",
    "StageResult",
    "accept_candidates",
    "aggregate_manifests",
    "aggregate_stage_reports",
    "load_page_labels",
    "score_fields",
    "score_labels",
    "score_page_types",
    "build_context",
    "build_layout_scorer",
    "candidate_to_field",
    "describe_stages",
    "fields_for_target_page",
    "generate_review",
    "mask_page_stage",
    "observe_page",
    "open_reference",
    "page_templates",
    "prepare_page",
    "recognize_path",
    "reference_page_for",
    "reference_page_for_field",
    "resolve_inputs",
    "run_batch",
    "run_stage",
    "target_box_to_reference",
    "verify_stage",
]
