"""Built-in stage implementations for the pipeline harness."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pymupdf

from formmask_core import (
    Config,
    PageMatch,
    PipelineContext,
    StageError,
    StageResult,
    page_to_numpy,
)
from formmask_core.config import PreprocessConfig, RecognitionConfig
from formmask_masking import resolve_field_box
from formmask_ocr import NativeTextEngine, extract_text
from formmask_pages import recognize_document, recognize_page
from formmask_pii import get_detector
from formmask_pipeline.document import (
    build_layout_scorer,
    mask_page_stage,
    normalized_target_image,
    observe_page,
    recognize_path,
    verify_stage,
)
from formmask_pipeline.pii import target_box_to_reference
from formmask_pipeline.routing import (
    fields_for_target_page,
    page_templates,
    reference_page_for,
)
from formmask_preprocess import preprocess_page
from formmask_registration import register_reference_to_target


@contextmanager
def _open_page(path: Path, page_number: int) -> Iterator[tuple[pymupdf.Document, pymupdf.Page]]:
    doc = pymupdf.open(str(path))
    try:
        yield doc, doc[page_number - 1]
    finally:
        doc.close()


def _require_config(context: PipelineContext) -> Config:
    if context.config is None:
        raise StageError("this stage requires --config")
    return context.config


def _reference_page_number(config: Config, page_type: str | None) -> int:
    return reference_page_for(config, page_type)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _stage_page_type(
    context: PipelineContext,
    config: Config,
    page_number: int,
    page_type: str | None,
) -> str | None:
    if page_type is not None:
        return page_type
    mapped = config.recognition.page_map.get(page_number)
    if mapped is not None:
        return mapped
    outcome = recognize_path(config, context.input_path)
    match = outcome.matches.get(page_number)
    return match.page_type if match is not None else None


def stage_inspect(context: PipelineContext, **options: Any) -> StageResult:
    doc = pymupdf.open(str(context.input_path))
    try:
        page_numbers = [context.page] if context.page is not None else list(range(1, doc.page_count + 1))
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
    preprocess_options = config.preprocess if config is not None else PreprocessConfig()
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
        },
        warnings=list(result.warnings),
    )


def stage_ocr(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    warnings: list[str] = []
    with _open_page(context.input_path, page_number) as (_doc, page):
        if config is None:
            ocr = NativeTextEngine().extract(page)
        else:
            observed = observe_page(config, page, page_number)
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


def stage_recognize(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    warnings: list[str] = []

    if config is None:
        with _open_page(context.input_path, page_number) as (_doc, page):
            text = NativeTextEngine().extract(page).text
        match = recognize_page(page_number, text, [], RecognitionConfig())
        data = match.to_dict()
        data["text_excerpt"] = text.strip()[:240]
        return StageResult(
            stage="recognize",
            ok=True,
            data=data,
            metrics={
                "page_type": match.page_type,
                "confidence": match.confidence,
                "method": match.method,
            },
            warnings=list(match.warnings),
        )

    templates = page_templates(config)
    # A declared sequence needs every page to decide repeats and boundaries.
    all_pages = bool(config.recognition.sequence)
    with _open_page(context.input_path, page_number) as (input_doc, _selected):
        numbers = (
            list(range(1, input_doc.page_count + 1))
            if all_pages
            else [page_number]
        )
        observed_pages = [
            observe_page(config, input_doc[number - 1], number)
            for number in numbers
        ]
        for observed in observed_pages:
            warnings.extend(observed.warnings)

        reference_doc = None
        try:
            try:
                reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
                layout_scorer = build_layout_scorer(
                    config,
                    reference_doc,
                    input_doc,
                    observed_pages,
                )
            except Exception as exc:  # noqa: BLE001 - diagnostic stage must report
                layout_scorer = None
                warnings.append(
                    f"layout fallback unavailable: {type(exc).__name__}: {exc}"
                )

            outcome = recognize_document(
                [observed.recognition_observation() for observed in observed_pages],
                templates,
                config.recognition,
                layout_scorer=layout_scorer,
            )
        finally:
            if reference_doc is not None:
                reference_doc.close()

        warnings.extend(outcome.warnings)
        match = outcome.matches.get(page_number)
        if match is None:
            match = recognize_page(
                page_number,
                "",
                templates,
                config.recognition,
            )

        override = options.get("page_type")
        if override is not None:
            if config.page_template(override) is None:
                raise StageError(f"unknown page type {override!r}")
            match = PageMatch(
                page=page_number,
                page_type=override,
                confidence=1.0,
                method="override",
                candidates=[
                    {"page_type": override, "confidence": 1.0, "method": "override"}
                ],
                warnings=list(match.warnings),
                text_source=match.text_source,
                ocr_engine=match.ocr_engine,
            )

        data = match.to_dict()
        observed_by_page = {observed.page: observed for observed in observed_pages}
        data["text_excerpt"] = observed_by_page[page_number].text.strip()[:240]
        if all_pages:
            data["document"] = {
                "page_count": len(observed_pages),
                "pages": [
                    outcome.matches[number].to_dict()
                    for number in numbers
                    if number in outcome.matches
                ],
                "layout_pages": sorted(outcome.layout_candidates),
            }
        warnings.extend(match.warnings)

    return StageResult(
        stage="recognize",
        ok=True,
        data=data,
        metrics={
            "page_type": match.page_type,
            "confidence": match.confidence,
            "method": match.method,
            "text_source": match.text_source,
            "ocr_engine": match.ocr_engine,
        },
        warnings=_dedupe(warnings),
    )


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


def _native_word_boxes(page: pymupdf.Page, words: list[Any]) -> list[tuple[str, list[float]]]:
    """Return native word boxes in the displayed page frame."""
    rotation = int(page.rotation) % 360
    output: list[tuple[str, list[float]]] = []
    for word in words:
        box = [float(value) for value in word.box]
        if rotation:
            rect = pymupdf.Rect(box) * page.rotation_matrix
            box = [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)]
        output.append((word.text, box))
    return output


def stage_pii(context: PipelineContext, **options: Any) -> StageResult:
    config = context.config
    page_number = context.resolve_page(1)
    detector_name = str(
        options.get("detector")
        or (config.pii.detector if config is not None else "regex")
    )
    language = str(
        options.get("language")
        or (config.pii.language if config is not None else "en")
    )
    model = options.get("model")
    if model is None and config is not None:
        model = config.pii.model
    page_type = options.get("page_type")
    warnings: list[str] = []
    registration = None
    transform = None
    words: list[tuple[str, list[float]]] = []

    if config is None:
        with _open_page(context.input_path, page_number) as (_doc, page):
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
                language=str(options.get("language") or "eng"),
            )
            ocr = extraction.ocr
            warnings.extend(extraction.warnings)
            if ocr.engine == "native":
                words = _native_word_boxes(page, ocr.words)
            else:
                words = [(word.text, list(word.box)) for word in ocr.words]
    else:
        with _open_page(context.input_path, page_number) as (input_doc, page):
            all_pages = bool(config.recognition.sequence)
            numbers = (
                list(range(1, input_doc.page_count + 1))
                if all_pages
                else [page_number]
            )
            observed_pages = [
                observe_page(config, input_doc[number - 1], number)
                for number in numbers
            ]
            for observed in observed_pages:
                warnings.extend(observed.warnings)
            observed = observed_pages[numbers.index(page_number)]
            ocr = observed.ocr
            transform = observed.preprocess.transform

            reference_doc = None
            try:
                try:
                    reference_doc = pymupdf.open(str(config.reference_pdf.resolve()))
                except Exception as exc:  # noqa: BLE001 - diagnostics must continue
                    warnings.append(
                        f"reference PDF unavailable: {type(exc).__name__}: {exc}"
                    )
                layout_scorer = None
                if reference_doc is not None:
                    try:
                        layout_scorer = build_layout_scorer(
                            config,
                            reference_doc,
                            input_doc,
                            observed_pages,
                        )
                    except Exception as exc:  # noqa: BLE001 - diagnostics must continue
                        warnings.append(
                            f"layout fallback unavailable: {type(exc).__name__}: {exc}"
                        )

                outcome = recognize_document(
                    [observed.recognition_observation() for observed in observed_pages],
                    page_templates(config),
                    config.recognition,
                    layout_scorer=layout_scorer,
                )
                warnings.extend(outcome.warnings)
                if page_type is None:
                    match = outcome.matches.get(page_number)
                    page_type = match.page_type if match is not None else None

                if page_type is not None:
                    if config.page_template(page_type) is None:
                        raise StageError(f"unknown page type {page_type!r}")
                    if reference_doc is not None:
                        try:
                            reference_page = reference_page_for(config, page_type)
                            target_image = normalized_target_image(
                                page,
                                observed.preprocess,
                                config.reference_dpi,
                            )
                            registration = register_reference_to_target(
                                reference_doc[reference_page - 1],
                                page,
                                config.reference_dpi,
                                tgt_image=target_image,
                            )
                        except Exception as exc:  # noqa: BLE001 - box mapping is optional
                            warnings.append(
                                "reference registration failed; PII boxes cannot "
                                f"become fields yet: {type(exc).__name__}: {exc}"
                            )
                        if registration is not None and registration.warning:
                            warnings.append(registration.warning)
                else:
                    warnings.append(
                        "page type could not be determined; PII candidates have no "
                        "reference-page box and cannot be accepted as fields"
                    )
            finally:
                if reference_doc is not None:
                    reference_doc.close()

            if ocr.engine == "native":
                words = _native_word_boxes(page, ocr.words)
            else:
                words = [(word.text, list(word.box)) for word in ocr.words]

    try:
        detector = get_detector(detector_name, language=language, model=model)
        candidates = detector.detect(
            ocr.text,
            page=page_number,
            page_type=page_type,
            words=words,
        )
    except Exception as exc:  # noqa: BLE001 - optional detectors fail in many ways
        message = f"{detector_name} PII detection failed: {type(exc).__name__}: {exc}"
        return StageResult(
            stage="pii",
            ok=False,
            data={"page": page_number, "page_type": page_type, "candidates": []},
            warnings=_dedupe(warnings + [message]),
            error=message,
        )

    min_confidence = options.get("min_confidence")
    if min_confidence is None and config is not None:
        min_confidence = config.pii.min_confidence
    if min_confidence is not None:
        threshold = float(min_confidence)
        candidates = [
            candidate for candidate in candidates if candidate.confidence >= threshold
        ]

    mapped = 0
    for candidate in candidates:
        box_ocr = [float(value) for value in candidate.box]
        if len(box_ocr) != 4:
            continue
        if ocr.engine == "native":
            box_source = box_ocr
            box_target = (
                transform.map_box(box_ocr) if transform is not None else list(box_ocr)
            )
        else:
            box_target = box_ocr
            box_source = (
                transform.unmap_box(box_ocr) if transform is not None else list(box_ocr)
            )
        candidate.box_source = box_source
        candidate.box_target = box_target
        candidate.box = box_source
        if registration is not None and registration.matrix is not None and config is not None:
            candidate.box_ref = target_box_to_reference(
                box_target,
                registration,
                config.reference_dpi,
            )
            if candidate.box_ref:
                mapped += 1

    if candidates and mapped == 0:
        warnings.append(
            "PII candidates have no reference-page boxes; run with a config whose "
            "reference PDF is available so the page can be registered before "
            "accepting them as fields"
        )

    counts: dict[str, int] = {}
    for candidate in candidates:
        counts[candidate.pii_type] = counts.get(candidate.pii_type, 0) + 1

    return StageResult(
        stage="pii",
        ok=True,
        data={
            "page": page_number,
            "page_type": page_type,
            "detector": detector.name,
            "text_source": ocr.engine,
            "preprocess": transform.to_dict() if transform is not None else None,
            "registration": registration.to_dict() if registration is not None else None,
            "candidates": [candidate.to_dict() for candidate in candidates],
        },
        metrics={
            "candidate_count": len(candidates),
            "by_type": counts,
            "mapped_boxes": mapped,
            "text_chars": len(ocr.text.strip()),
            "engine": ocr.engine,
        },
        warnings=_dedupe(warnings),
    )



def stage_mask(context: PipelineContext, **options: Any) -> StageResult:
    return mask_page_stage(context, page_type=options.get("page_type"))


def stage_verify(context: PipelineContext, **options: Any) -> StageResult:
    output = options.get("output")
    return verify_stage(
        context,
        output_path=Path(output) if output else None,
        page_numbers=options.get("page_numbers"),
    )
