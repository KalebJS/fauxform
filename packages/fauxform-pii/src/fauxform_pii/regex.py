"""Deterministic regex PII detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from fauxform_core.schemas import PiiCandidate
from fauxform_pii.boxes import span_key, text_span_box

_PATTERNS: dict[str, tuple[str, float]] = {
    "email": (r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", 0.9),
    # Separators may be spaces, hyphens or nothing.  The space form covers
    # comb-style fields that render "9 8 7 6 5 4 3 2 1".
    "ssn": (
        r"(?<!\d)(?<!\d[ \t-])\d(?:[ \t-]?\d){8}(?![ \t-]?\d)",
        0.85,
    ),
    "phone": (
        r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}(?!\w)",
        0.8,
    ),
    "account": (r"(?<!\w)\d{4}[ -]\d{4}[ -]\d{4}(?:[ -]\d{4})?(?!\w)", 0.75),
    "date": (r"(?<!\w)\d{1,2}[/-]\d{1,2}[/-]\d{2,4}(?!\w)", 0.7),
    "address": (
        r"(?<!\w)\d{1,6}[ \t]+(?:[A-Za-z][\w'.-]*[ \t]+){1,5}"
        r"(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr|"
        r"Court|Ct|Way|Place|Pl|Terrace|Ter|Highway|Hwy|Circle|Cir|"
        r"Parkway|Pkwy)\.?(?!\w)",
        0.65,
    ),
    # A bare five-digit run is ambiguous (form numbers, amounts).  Keep the
    # confidence low; the form-label detector raises it when a ZIP label is
    # nearby, and every candidate is reviewed before acceptance.
    "zip": (r"(?<!\d)\d{5}(?:-\d{4})?(?![\dA-Za-z])", 0.5),
}


@dataclass
class RegexDetector:
    name: str = "regex"

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
        words: Sequence[Any] | None = None,
    ) -> list[PiiCandidate]:
        raw: list[tuple[int, int, str, str, float]] = []
        for pii_type, (pattern, confidence) in _PATTERNS.items():
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                raw.append(
                    (
                        match.start(),
                        match.end(),
                        match.group(0),
                        pii_type,
                        confidence,
                    )
                )

        # Assign a per-span occurrence in document order before overlap
        # filtering, so two equal values map to two different word boxes.
        raw.sort(key=lambda item: (item[0], -(item[1] - item[0])))
        occurrences: dict[str, int] = {}
        matches: list[tuple[int, int, PiiCandidate]] = []
        for start, end, span, pii_type, confidence in raw:
            key = span_key(span)
            occurrence = occurrences.get(key, 0)
            occurrences[key] = occurrence + 1
            matches.append(
                (
                    start,
                    end,
                    PiiCandidate(
                        page=page,
                        page_type=page_type,
                        text=span,
                        pii_type=pii_type,
                        confidence=confidence,
                        box=(
                            text_span_box(words, span, occurrence=occurrence)
                            if words
                            else []
                        ),
                        source=self.name,
                    ),
                )
            )

        candidates = []
        occupied: list[tuple[int, int]] = []
        for start, end, candidate in matches:
            if any(start < used_end and end > used_start for used_start, used_end in occupied):
                continue
            occupied.append((start, end))
            candidates.append(candidate)
        return candidates
