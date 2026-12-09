"""Deterministic regex PII detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from formmask_core.schemas import PiiCandidate
from formmask_pii.boxes import text_span_box

_PATTERNS: dict[str, tuple[str, float]] = {
    "email": (r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", 0.9),
    "ssn": (r"(?<!\w)\d{3}-\d{2}-\d{4}(?!\w)", 0.9),
    "phone": (
        r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}(?!\w)",
        0.8,
    ),
    "account": (r"(?<!\w)\d{4}[ -]\d{4}[ -]\d{4}(?:[ -]\d{4})?(?!\w)", 0.75),
    "date": (r"(?<!\w)\d{1,2}[/-]\d{1,2}[/-]\d{2,4}(?!\w)", 0.7),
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
        matches: list[tuple[int, int, PiiCandidate]] = []
        for pii_type, (pattern, confidence) in _PATTERNS.items():
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                span = match.group(0)
                matches.append(
                    (
                        match.start(),
                        match.end(),
                        PiiCandidate(
                            page=page,
                            page_type=page_type,
                            text=span,
                            pii_type=pii_type,
                            confidence=confidence,
                            box=text_span_box(words, span) if words else [],
                            source=self.name,
                        ),
                    )
                )

        matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
        candidates = []
        occupied: list[tuple[int, int]] = []
        for start, end, candidate in matches:
            if any(start < used_end and end > used_start for used_start, used_end in occupied):
                continue
            occupied.append((start, end))
            candidates.append(candidate)
        return candidates
