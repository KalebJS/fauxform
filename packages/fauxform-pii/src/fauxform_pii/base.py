"""Protocol for PII detectors."""

from __future__ import annotations

from typing import Any, Protocol, Sequence

from fauxform_core.schemas import PiiCandidate


class PiiDetector(Protocol):
    name: str

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
        words: Sequence[Any] | None = None,
    ) -> list[PiiCandidate]: ...
