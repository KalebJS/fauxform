"""Run several PII detectors and merge their candidates deterministically.

Dynamic parse pages need a detector union: ``forms`` for label-backed values,
``regex`` for structured identifiers and optionally ``presidio`` for names and
addresses.  The detectors overlap freely, so the union keeps one candidate per
visual span instead of stacking bars on the same pixels.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from fauxform_core.schemas import PiiCandidate
from fauxform_pii.factory import get_detector


def _area(box: Sequence[float]) -> float:
    if len(box) != 4:
        return 0.0
    return max(0.0, float(box[2]) - float(box[0])) * max(
        0.0, float(box[3]) - float(box[1])
    )


def _intersection(first: Sequence[float], second: Sequence[float]) -> float:
    if len(first) != 4 or len(second) != 4:
        return 0.0
    width = min(float(first[2]), float(second[2])) - max(
        float(first[0]), float(second[0])
    )
    height = min(float(first[3]), float(second[3])) - max(
        float(first[1]), float(second[1])
    )
    return width * height if width > 0 and height > 0 else 0.0


def _overlap_ratio(first: Sequence[float], second: Sequence[float]) -> float:
    smaller = min(_area(first), _area(second))
    if smaller <= 0:
        return 0.0
    return _intersection(first, second) / smaller


def merge_candidates(
    candidates: Iterable[PiiCandidate],
    *,
    overlap_threshold: float = 0.5,
) -> list[PiiCandidate]:
    """Return one candidate per visual span.

    Label-backed candidates win over bare regex fragments, then higher
    confidence wins, then the larger box wins (a full address subsumes its ZIP
    fragment).  Candidates that do not overlap are all kept, so two occurrences
    of the same value on different lines stay distinct.
    """
    ordered = sorted(
        candidates,
        key=lambda candidate: (
            1 if candidate.label else 0,
            float(candidate.confidence or 0.0),
            _area(candidate.box),
        ),
        reverse=True,
    )
    accepted: list[PiiCandidate] = []
    for candidate in ordered:
        if any(
            _overlap_ratio(candidate.box, existing.box) >= overlap_threshold
            for existing in accepted
        ):
            continue
        accepted.append(candidate)
    return sorted(
        accepted,
        key=lambda candidate: (
            int(candidate.page or 0),
            float(candidate.box[1]) if len(candidate.box) == 4 else 0.0,
            float(candidate.box[0]) if len(candidate.box) == 4 else 0.0,
            candidate.pii_type,
            candidate.text,
        ),
    )


def detect_union(
    text: str,
    detectors: Sequence[str],
    *,
    page: int,
    page_type: str | None = None,
    words: Sequence[Any] | None = None,
    language: str = "en",
    model: str | None = None,
) -> list[PiiCandidate]:
    """Run every configured detector and return the merged candidate list.

    Missing optional detectors raise ``MissingDependency``; the dynamic parse
    caller decides whether ``on_low_ocr`` allows a safe escalation.
    """
    candidates: list[PiiCandidate] = []
    for name in detectors:
        detector = get_detector(name, language=language, model=model)
        candidates.extend(
            detector.detect(
                text,
                page=page,
                page_type=page_type,
                words=words,
            )
        )
    return merge_candidates(candidates)


__all__ = ["detect_union", "merge_candidates"]
