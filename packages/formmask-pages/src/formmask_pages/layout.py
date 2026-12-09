"""Layout-similarity page recognition placeholder."""

from __future__ import annotations

from dataclasses import dataclass

from formmask_core.schemas import PageMatch, PageTemplate


@dataclass
class LayoutRecognizer:
    templates: list[PageTemplate]

    def recognize(self, page: int, text: str) -> PageMatch:
        return PageMatch(
            page=page,
            page_type=None,
            confidence=0.0,
            method="layout",
            warnings=["layout recognition is scaffolded; rules and sequence run first"],
        )
