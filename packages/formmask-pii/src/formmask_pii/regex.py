"""Deterministic regex PII detection."""

from __future__ import annotations

import re
from dataclasses import dataclass

from formmask_core.schemas import PiiCandidate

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
    ) -> list[PiiCandidate]:
        matches: list[tuple[int, int, PiiCandidate]] = []
        for pii_type, (pattern, confidence) in _PATTERNS.items():
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                matches.append(
                    (
                        match.start(),
                        match.end(),
                        PiiCandidate(
                            page=page,
                            page_type=page_type,
                            text=match.group(0),
                            pii_type=pii_type,
                            confidence=confidence,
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
