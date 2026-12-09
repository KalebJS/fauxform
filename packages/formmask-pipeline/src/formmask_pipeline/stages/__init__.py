"""Built-in stage implementations for the pipeline harness."""

from __future__ import annotations

from formmask_pipeline.stages.basic import (
    stage_inspect,
    stage_ocr,
    stage_preprocess,
)
from formmask_pipeline.stages.masking import stage_mask, stage_verify
from formmask_pipeline.stages.recognition import stage_recognize
from formmask_pipeline.stages.registration import stage_locate, stage_register
from formmask_pipeline.stages.sensitive import stage_pii

__all__ = [
    "stage_inspect",
    "stage_locate",
    "stage_mask",
    "stage_ocr",
    "stage_pii",
    "stage_preprocess",
    "stage_recognize",
    "stage_register",
    "stage_verify",
]
