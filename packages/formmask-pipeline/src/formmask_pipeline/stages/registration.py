"""Registration and field-location stages."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

from formmask_core import PipelineContext, StageResult
from formmask_masking import resolve_field_box
from formmask_pipeline.observe import normalized_target_image
from formmask_pipeline.routing import fields_for_target_page
from formmask_pipeline.stages._common import (
    _reference_page_number,
    _require_config,
    _stage_page_type,
)
from formmask_preprocess import preprocess_page
from formmask_registration import register_reference_to_target


def stage_register(context: PipelineContext, **options: Any) -> StageResult:
    config = _require_config(context)
    page_number = context.resolve_page(1)
    page_type = _stage_page_type(context, config, page_number, options.get("page_type"))
    if page_type is None:
        return StageResult(
            stage="register",
            ok=False,
            error="page type could not be determined",
        )
    reference_page = _reference_page_number(config, page_type)
    ref_doc = pymupdf.open(str(config.reference_pdf.resolve()))
    try:
        tgt_doc = pymupdf.open(str(context.input_path))
        try:
            target_page = tgt_doc[page_number - 1]
            preprocess = preprocess_page(
                target_page,
                config.preprocess,
                dpi=config.reference_dpi,
            )
            target_image = normalized_target_image(
                target_page,
                preprocess,
                config.reference_dpi,
            )
            registration = register_reference_to_target(
                ref_doc[reference_page - 1],
                target_page,
                config.reference_dpi,
                tgt_image=target_image,
            )
        finally:
            tgt_doc.close()
    finally:
        ref_doc.close()

    data = {
        "page": page_number,
        "page_type": page_type,
        "reference_page": reference_page,
        "preprocess": preprocess.transform.to_dict(),
        "inlier_ratio": registration.inlier_ratio,
        "inliers": registration.inliers,
        "scale": registration.scale,
        "angle_deg": registration.angle_deg,
        "method": registration.method,
        "warning": registration.warning,
        "matrix": registration.matrix.tolist() if registration.matrix is not None else None,
    }
    return StageResult(
        stage="register",
        ok=True,
        data=data,
        metrics={
            "inlier_ratio": registration.inlier_ratio,
            "inliers": registration.inliers,
            "scale": registration.scale,
            "angle_deg": registration.angle_deg,
            "method": registration.method,
        },
        warnings=list(preprocess.warnings)
        + ([registration.warning] if registration.warning else []),
    )


def stage_locate(context: PipelineContext, **options: Any) -> StageResult:
    config = _require_config(context)
    page_number = context.resolve_page(1)
    page_type = _stage_page_type(context, config, page_number, options.get("page_type"))
    if page_type is None:
        return StageResult(
            stage="locate",
            ok=False,
            error="page type could not be determined",
        )
    reference_page = _reference_page_number(config, page_type)
    config_dir = context.config_dir or Path(".")

    ref_doc = pymupdf.open(str(config.reference_pdf.resolve()))
    try:
        tgt_doc = pymupdf.open(str(context.input_path))
        try:
            target_page = tgt_doc[page_number - 1]
            preprocess = preprocess_page(
                target_page,
                config.preprocess,
                dpi=config.reference_dpi,
            )
            target_image = normalized_target_image(
                target_page,
                preprocess,
                config.reference_dpi,
            )
            registration = register_reference_to_target(
                ref_doc[reference_page - 1],
                target_page,
                config.reference_dpi,
                tgt_image=target_image,
            )
            fields = fields_for_target_page(config, page_number, page_type)

            rows = []
            warnings = list(preprocess.warnings)
            for field in fields:
                box, score, warning = resolve_field_box(
                    field,
                    target_page,
                    config,
                    registration,
                    config_dir,
                    tgt_image=target_image,
                )
                rows.append(
                    {
                        "name": field.name,
                        "page_type": field.page_type,
                        "box": box,
                        "box_source": preprocess.transform.unmap_box(box) if box else None,
                        "anchor_score": score,
                        "warning": warning,
                    }
                )
                if warning:
                    warnings.append(warning)
        finally:
            tgt_doc.close()
    finally:
        ref_doc.close()

    return StageResult(
        stage="locate",
        ok=True,
        data={
            "page": page_number,
            "page_type": page_type,
            "preprocess": preprocess.transform.to_dict(),
            "fields": rows,
        },
        metrics={
            "field_count": len(rows),
            "resolved": sum(1 for row in rows if row["box"] is not None),
            "registration_inliers": registration.inliers,
            "registration_inlier_ratio": registration.inlier_ratio,
        },
        warnings=warnings,
    )
