"""Inspection, preprocessing and OCR stages."""

from __future__ import annotations

from typing import Any

import pymupdf

from formmask_core import PipelineContext, StageResult, page_to_numpy
from formmask_core.config import PreprocessConfig
from formmask_ocr import NativeTextEngine, extract_text
from formmask_pipeline.observe import observe_page
from formmask_pipeline.stages._common import _open_page
from formmask_preprocess import preprocess_page


def stage_inspect(context: PipelineContext, **options: Any) -> StageResult:
    doc = pymupdf.open(str(context.input_path))
    try:
        page_numbers = (
            [context.resolve_page()]
            if context.page is not None
            else list(range(1, doc.page_count + 1))
        )
        pages = []
        for number in page_numbers:
            page = doc[number - 1]
            text = page.get_text("text")
            try:
                label = page.get_label()
            except Exception:
                label = None
            pages.append(
                {
                    "page": number,
                    "width": page.rect.width,
                    "height": page.rect.height,
                    "rotation": page.rotation,
                    "label": label,
                    "text_chars": len(text.strip()),
                    "text_excerpt": text.strip()[:240],
                }
            )
        return StageResult(
            stage="inspect",
            ok=True,
            data={"page_count": doc.page_count, "pages": pages},
            metrics={"page_count": doc.page_count, "pages_inspected": len(pages)},
        )
    finally:
        doc.close()


def stage_preprocess(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    # No config means no preprocessing policy: keep the raw page frame instead
    # of silently applying the default content crop.
    preprocess_options = (
        config.preprocess if config is not None else PreprocessConfig(crop="off")
    )
    dpi = config.reference_dpi if config is not None else 150
    page_number = context.resolve_page(1)
    with _open_page(context.input_path, page_number) as (_doc, page):
        result = preprocess_page(page, preprocess_options, dpi=dpi)
        data = {
            "page": page_number,
            "dpi": dpi,
            "transform": result.transform.to_dict(),
            "page_size": [page.rect.width, page.rect.height],
            "normalized_size": [
                result.transform.normalized_width,
                result.transform.normalized_height,
            ],
            "raster": result.raster,
            "orientation": {
                "rotation_deg": result.orientation.rotation_deg,
                "confidence": result.orientation.confidence,
                "method": result.orientation.method,
            },
            "crop": {
                "box": list(result.crop.box) if result.crop.box is not None else None,
                "coverage": result.crop.coverage,
                "method": result.crop.method,
            },
            "deskew": {
                "mode": result.deskew.mode,
                "angle_deg": result.deskew.angle_deg,
                "applied_deg": result.deskew.applied_deg,
                "method": result.deskew.method,
            },
            "perspective": result.perspective.to_manifest(page_number),
        }
    return StageResult(
        stage="preprocess",
        ok=True,
        data=data,
        metrics={
            "identity": result.transform.is_identity,
            "raster": result.raster,
            "rotation_deg": result.transform.rotation_deg,
            "crop_box": list(result.transform.crop_box)
            if result.transform.crop_box is not None
            else None,
            "crop_coverage": result.crop.coverage,
            "deskew_deg": result.deskew.angle_deg,
            "deskew_applied_deg": result.deskew.applied_deg,
            "perspective_method": result.perspective.method,
            "perspective_applied": result.transform.perspective_quad is not None,
        },
        warnings=list(result.warnings),
    )


def stage_ocr(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    warnings: list[str] = []
    with _open_page(context.input_path, page_number) as (_doc, page):
        if config is None:
            language = str(options.get("language") or "eng")
            native = NativeTextEngine().extract(page)
            need_ocr = len(native.text.strip()) < 20
            image = page_to_numpy(page, dpi=300) if need_ocr else None
            extraction = extract_text(
                page,
                mode="auto",
                engine="auto",
                image=image,
                dpi=300,
                native=native,
                language=language,
            )
            ocr = extraction.ocr
            warnings = extraction.warnings
        else:
            observed = observe_page(
                config,
                page,
                page_number,
                language=(
                    str(options["language"]) if options.get("language") else None
                ),
            )
            ocr = observed.ocr
            warnings = observed.warnings
        data = ocr.to_dict()
    return StageResult(
        stage="ocr",
        ok=True,
        data=data,
        metrics={
            "word_count": len(ocr.words),
            "line_count": len(ocr.lines),
            "text_chars": len(ocr.text.strip()),
            "engine": ocr.engine,
            "used_ocr": ocr.engine != "native",
        },
        warnings=warnings,
    )
