"""PII detection helpers shared by the stage, batch runner and queue."""

from __future__ import annotations

import pymupdf

from fauxform_core.config import Config
from fauxform_core.render import pt_to_px, px_to_pt
from fauxform_core.schemas import PageTransform, PiiCandidate
from fauxform_ocr import OcrPage
from fauxform_pii import detect_union, get_detector
from fauxform_pii.workflow import accept_candidates, candidate_to_field
from fauxform_registration import Registration


def word_entries(
    page: pymupdf.Page,
    ocr: OcrPage,
) -> list[tuple[str, list[float], float | None]]:
    """Return OCR words in the page's displayed frame with confidence.

    Native PyMuPDF boxes are in the raw page frame, so a page ``/Rotate`` must
    be applied. External OCR runs on the normalized raster and is already in
    the displayed frame.  Native words have ``confidence=None``.
    """
    if ocr.engine != "native":
        return [
            (word.text, [float(value) for value in word.box], word.confidence)
            for word in ocr.words
        ]
    rotation = int(page.rotation) % 360
    output: list[tuple[str, list[float], float | None]] = []
    for word in ocr.words:
        box = [float(value) for value in word.box]
        if rotation:
            rect = pymupdf.Rect(box) * page.rotation_matrix
            box = [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)]
        output.append((word.text, box, word.confidence))
    return output


def word_boxes(
    page: pymupdf.Page,
    ocr: OcrPage,
    *,
    min_confidence: float | None = None,
) -> list[tuple[str, list[float]]]:
    """Return OCR words in the displayed frame, optionally confidence-filtered.

    Only words used for PII detection are filtered.  ``confidence=None``
    native words are always kept; recognition keeps the unfiltered OCR text.
    """
    threshold = None if min_confidence is None else float(min_confidence)
    return [
        (text, box)
        for text, box, confidence in word_entries(page, ocr)
        if threshold is None or confidence is None or confidence >= threshold
    ]


def detect_candidates(
    text: str,
    words: list[tuple[str, list[float]]],
    *,
    page: int,
    page_type: str | None,
    transform: PageTransform | None,
    registration: Registration | None,
    config: Config | None,
    detector: str = "regex",
    language: str = "en",
    model: str | None = None,
    min_confidence: float | None = None,
    ocr_engine: str = "native",
    reference_frame: bool = False,
    scan_source: str = "target",
) -> tuple[list[PiiCandidate], int, list[str]]:
    """Detect PII with one detector and map it into source/target/reference frames.

    Returns ``(candidates, mapped, warnings)``.  ``mapped`` counts candidates
    with a usable reference-page box; only those can become fields.  When
    ``reference_frame`` is true the page being scanned *is* the reference page,
    so its word boxes are already reference boxes.
    """
    selected = get_detector(detector, language=language, model=model)
    candidates = selected.detect(text, page=page, page_type=page_type, words=words)
    return _map_candidates(
        candidates,
        min_confidence=min_confidence,
        transform=transform,
        registration=registration,
        config=config,
        ocr_engine=ocr_engine,
        reference_frame=reference_frame,
        scan_source=scan_source,
    )


def detect_candidates_union(
    text: str,
    words: list[tuple[str, list[float]]],
    *,
    page: int,
    page_type: str | None,
    transform: PageTransform | None,
    registration: Registration | None,
    config: Config | None,
    detectors: list[str],
    language: str = "en",
    model: str | None = None,
    min_confidence: float | None = None,
    ocr_engine: str = "native",
    scan_source: str = "target",
) -> tuple[list[PiiCandidate], int, list[str]]:
    """Run several detectors, merge overlaps and map every candidate once."""
    candidates = detect_union(
        text,
        detectors,
        page=page,
        page_type=page_type,
        words=words,
        language=language,
        model=model,
    )
    return _map_candidates(
        candidates,
        min_confidence=min_confidence,
        transform=transform,
        registration=registration,
        config=config,
        ocr_engine=ocr_engine,
        reference_frame=False,
        scan_source=scan_source,
    )


def _map_candidates(
    candidates: list[PiiCandidate],
    *,
    min_confidence: float | None,
    transform: PageTransform | None,
    registration: Registration | None,
    config: Config | None,
    ocr_engine: str,
    reference_frame: bool,
    scan_source: str,
) -> tuple[list[PiiCandidate], int, list[str]]:
    if min_confidence is not None:
        threshold = float(min_confidence)
        candidates = [
            candidate for candidate in candidates if candidate.confidence >= threshold
        ]

    mapped = 0
    warnings: list[str] = []
    for candidate in candidates:
        candidate.scan_source = scan_source
        box_ocr = [float(value) for value in candidate.box]
        if len(box_ocr) != 4:
            continue
        if reference_frame:
            candidate.box_source = list(box_ocr)
            candidate.box_target = list(box_ocr)
            candidate.box = list(box_ocr)
            candidate.box_ref = list(box_ocr)
            mapped += 1
            continue
        if ocr_engine == "native":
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
    return candidates, mapped, warnings


def target_box_to_reference(
    box: list[float],
    registration: Registration,
    dpi: int,
) -> list[float]:
    """Map a normalized target-page box in points to reference points.

    The registration matrix maps reference pixels to normalized target pixels,
    so invert it corner-by-corner and reduce the result to axis-aligned bounds.
    """
    if len(box) != 4:
        return []
    if registration.matrix is None:
        return []
    x0, y0, x1, y1 = (float(value) for value in box)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    mapped = [
        registration.unapply(pt_to_px(x, dpi), pt_to_px(y, dpi)) for x, y in corners
    ]
    xs = [point[0] for point in mapped]
    ys = [point[1] for point in mapped]
    return [
        px_to_pt(min(xs), dpi),
        px_to_pt(min(ys), dpi),
        px_to_pt(max(xs), dpi),
        px_to_pt(max(ys), dpi),
    ]


__all__ = [
    "accept_candidates",
    "candidate_to_field",
    "detect_candidates",
    "detect_candidates_union",
    "target_box_to_reference",
    "word_boxes",
    "word_entries",
]
