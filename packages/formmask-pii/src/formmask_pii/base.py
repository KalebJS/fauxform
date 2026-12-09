"""Protocol for PII detectors."""

from __future__ import annotations

from typing import Protocol

from formmask_core.schemas import PiiCandidate


class PiiDetector(Protocol):
    name: str

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
    ) -> list[PiiCandidate]: ...
