"""Per-page observation, OCR and whole-document recognition."""

from __future__ import annotations

from dataclasses import dataclass, field
from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

from formmask_core import Config, page_to_numpy
from formmask_ocr import NativeTextEngine, OcrExtraction, OcrPage, extract_text
from formmask_pages import (
    LayoutRecognizer,
    RecognitionOutcome,
    recognize_document,
)
from formmask_pages import (
    PageObservation as RecognitionObservation,
)
from formmask_pipeline.routing import page_templates
from formmask_pipeline.util import dedupe
from formmask_preprocess import (
    PreprocessResult,
    apply_transform_to_image,
    preprocess_page,
)


def _preprocess_result(
    config: Config,
    target_page: pymupdf.Page,
) -> PreprocessResult:
    return preprocess_page(
        target_page,
        config.preprocess,
        dpi=config.reference_dpi,
    )


_HEADING_TOP_FRACTION = 0.20
_HEADING_MAX_LINES = 3


def page_heading(ocr: OcrPage) -> str | None:
    """Return top-band text for visible-heading recognition.

    Native extraction and both OCR adapters populate ``lines`` with boxes in
    PDF points, so a top band is comparable across engines.  Only the top
    ~20% (up to a few lines) is returned; body text must never feed the
    heading matcher.  Engines that provide text without line boxes fall back
    to the first few lines.
    """
    if ocr.lines:
        limit = max(0.0, float(ocr.height) * _HEADING_TOP_FRACTION)
        lines: list[tuple[float, float, str]] = []
        for line in ocr.lines:
            text = " ".join(str(line.text).split())
            if not text or len(line.box) < 4:
                continue
            y0 = float(line.box[1])
            if y0 > limit:
                continue
            lines.append((y0, float(line.box[0]), text))
        if not lines:
            return None
        lines.sort(key=lambda item: (item[0], item[1]))
        return "\n".join(text for _y0, _x0, text in lines[:_HEADING_MAX_LINES])

    text_lines = [
        " ".join(line.split())
        for line in str(ocr.text).splitlines()
        if line.strip()
    ]
    if not text_lines:
        return None
    return "\n".join(text_lines[:_HEADING_MAX_LINES])


def normalized_target_image(
    target_page: pymupdf.Page,
    preprocess: PreprocessResult,
    dpi: int,
) -> np.ndarray:
    """Render the target page in the frame registration and anchors use."""
    image = page_to_numpy(target_page, dpi=dpi)
    return apply_transform_to_image(image, preprocess.transform, dpi=dpi)


@dataclass
class ObservedPage:
    """Preprocessing and text extraction for one page, reused by recognition."""

    page: int
    preprocess: PreprocessResult
    ocr: OcrPage
    warnings: list[str] = field(default_factory=list)
    label: str | None = None
    bookmark: str | None = None

    @property
    def text(self) -> str:
        return self.ocr.text

    @property
    def text_source(self) -> str:
        return self.ocr.engine

    @property
    def ocr_engine(self) -> str | None:
        return self.ocr.engine if self.ocr.engine != "native" else None

    @property
    def heading(self) -> str | None:
        return page_heading(self.ocr)

    def recognition_observation(self) -> RecognitionObservation:
        return RecognitionObservation(
            page=self.page,
            text=self.text,
            text_source=self.text_source,
            ocr_engine=self.ocr_engine,
            label=self.label,
            bookmark=self.bookmark,
            heading=self.heading,
        )


def document_bookmarks(doc: pymupdf.Document) -> dict[int, str]:
    """Map 1-based page numbers to the first outline title that targets them."""
    bookmarks: dict[int, str] = {}
    try:
        toc = doc.get_toc(simple=True)
    except Exception:  # noqa: BLE001 - malformed outlines must not block recognition
        return bookmarks
    for _level, title, page in toc:
        if page and page >= 1 and page not in bookmarks:
            bookmarks[int(page)] = str(title)
    return bookmarks


def page_label(page: pymupdf.Page) -> str | None:
    try:
        return page.get_label() or None
    except Exception:  # noqa: BLE001 - labels are optional metadata
        return None


def observe_page(
    config: Config,
    target_page: pymupdf.Page,
    page_number: int,
    *,
    bookmark: str | None = None,
    language: str | None = None,
) -> ObservedPage:
    """Preprocess a page and extract recognition text exactly once."""
    preprocess = _preprocess_result(config, target_page)
    recognition = config.recognition
    native = NativeTextEngine().extract(target_page)
    need_ocr = recognition.ocr == "always" or (
        recognition.ocr == "auto"
        and len(native.text.strip()) < recognition.ocr_min_chars
    )
    image = (
        normalized_target_image(target_page, preprocess, config.reference_dpi)
        if need_ocr
        else None
    )
    extraction = extract_text(
        target_page,
        mode=recognition.ocr,
        engine=recognition.ocr_engine,
        min_native_chars=recognition.ocr_min_chars,
        image=image,
        dpi=config.reference_dpi,
        native=native,
        language=language or recognition.ocr_language,
    )
    return ObservedPage(
        page=page_number,
        preprocess=preprocess,
        ocr=extraction.ocr,
        warnings=list(preprocess.warnings) + list(extraction.warnings),
        label=page_label(target_page),
        bookmark=bookmark,
    )


def reobserve_with_policy(
    config: Config,
    target_page: pymupdf.Page,
    observed: ObservedPage,
    *,
    ocr_mode: str = "always",
    ocr_engine: str = "rapidocr",
) -> tuple[ObservedPage, OcrExtraction]:
    """Re-run OCR for a dynamic page without recomputing its preprocessing.

    Recognition may have used native text (a printed header is enough), but a
    ``redact_detected`` policy can force a real OCR engine over the handwritten
    body.  The existing ``PreprocessResult`` is reused, so the new word boxes
    stay in the same normalized frame as registration and masking.
    """
    image = (
        normalized_target_image(
            target_page,
            observed.preprocess,
            config.reference_dpi,
        )
        if ocr_mode != "never"
        else None
    )
    native = NativeTextEngine().extract(target_page)
    extraction = extract_text(
        target_page,
        mode=ocr_mode,
        engine=ocr_engine,
        min_native_chars=config.recognition.ocr_min_chars,
        image=image,
        dpi=config.reference_dpi,
        native=native,
        language=config.recognition.ocr_language,
    )
    updated = dataclass_replace(
        observed,
        ocr=extraction.ocr,
        warnings=dedupe(list(observed.warnings) + list(extraction.warnings)),
    )
    return updated, extraction


def build_layout_scorer(
    config: Config,
    reference_doc: pymupdf.Document,
    input_doc: pymupdf.Document,
    observed_pages: list[ObservedPage],
):
    """Build a lazy ORB layout scorer for unresolved document pages."""
    if not config.recognition.layout_fallback:
        return None
    templates = page_templates(config)
    if len(templates) <= 1:
        return None

    observed_by_page = {observed.page: observed for observed in observed_pages}
    recognizer: LayoutRecognizer | None = None

    def get_recognizer() -> LayoutRecognizer:
        nonlocal recognizer
        if recognizer is None:
            images = {}
            for template in templates:
                if 1 <= template.reference_page <= reference_doc.page_count:
                    images[template.page_type] = page_to_numpy(
                        reference_doc[template.reference_page - 1],
                        dpi=config.reference_dpi,
                    )
            recognizer = LayoutRecognizer.from_images(templates, images)
        return recognizer

    def score(page_number: int) -> list[dict[str, Any]]:
        observed = observed_by_page.get(page_number)
        if observed is None or page_number < 1 or page_number > input_doc.page_count:
            return []
        scorer = get_recognizer()
        if not scorer.templates:
            return []
        image = normalized_target_image(
            input_doc[page_number - 1],
            observed.preprocess,
            config.reference_dpi,
        )
        return scorer.score(image)

    return score


def recognize_pages(
    config: Config,
    input_doc: pymupdf.Document,
    page_numbers: list[int],
) -> tuple[RecognitionOutcome, list[ObservedPage], list[str]]:
    """Observe ``page_numbers`` and run the whole-document cascade.

    Callers pass every page when a declared sequence needs repeats and
    boundaries; otherwise a single page keeps OCR proportional to the work.
    Returns the outcome, the observations and layout-fallback warnings.
    """
    bookmarks = document_bookmarks(input_doc)
    observed_pages = [
        observe_page(
            config,
            input_doc[number - 1],
            number,
            bookmark=bookmarks.get(number),
        )
        for number in page_numbers
    ]
    warnings: list[str] = []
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
        except Exception as exc:  # noqa: BLE001 - recognition works without layout
            layout_scorer = None
            warnings.append(
                f"layout fallback unavailable: {type(exc).__name__}: {exc}"
            )
        outcome = recognize_document(
            [observed.recognition_observation() for observed in observed_pages],
            page_templates(config),
            config.recognition,
            layout_scorer=layout_scorer,
        )
        return outcome, observed_pages, warnings
    finally:
        if reference_doc is not None:
            reference_doc.close()


def recognize_path(config: Config, input_path: Path) -> RecognitionOutcome:
    """Observe and recognize every page in a PDF without masking it."""
    input_doc = pymupdf.open(str(input_path))
    try:
        outcome, _observed, _warnings = recognize_pages(
            config,
            input_doc,
            list(range(1, input_doc.page_count + 1)),
        )
        return outcome
    finally:
        input_doc.close()
