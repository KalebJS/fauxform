"""Built-in stage implementations for the pipeline harness."""

from __future__ import annotations

from fauxform_pipeline.stages.basic import (
    stage_inspect,
    stage_ocr,
    stage_preprocess,
)
from fauxform_pipeline.stages.masking import stage_mask, stage_verify
from fauxform_pipeline.stages.recognition import stage_recognize
from fauxform_pipeline.stages.registration import stage_locate, stage_register
from fauxform_pipeline.stages.sensitive import stage_pii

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
