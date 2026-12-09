"""Ordered page sequence fallback.

Scaffold limitation: only a repeated *last* sequence entry expands beyond the
declared list. Mid-sequence repeats and optional pages land with the full
sequence matcher.
"""

from __future__ import annotations

from dataclasses import dataclass

from formmask_core.config import SequenceEntry
from formmask_core.schemas import PageMatch, PageTemplate


@dataclass
class OrderedRecognizer:
    templates: list[PageTemplate]
    sequence: list[SequenceEntry]

    def recognize(self, page: int, text: str) -> PageMatch:
        page_type = _page_type_for_page(self.sequence, page - 1)
        known = {template.page_type for template in self.templates}
        warnings: list[str] = []
        if page_type is None:
            if len(self.templates) == 1:
                page_type = self.templates[0].page_type
                warnings.append("sequence exhausted; using the only template")
            else:
                return PageMatch(
                    page=page,
                    page_type=None,
                    confidence=0.0,
                    method="sequence",
                    warnings=["sequence does not define this page"],
                )
        elif page_type not in known:
            warnings.append(f"sequence page type {page_type!r} has no reference page")

        return PageMatch(
            page=page,
            page_type=page_type,
            confidence=1.0 if page_type in known else 0.0,
            method="sequence",
            candidates=[{"page_type": page_type, "confidence": 1.0, "method": "sequence"}],
            warnings=warnings,
        )


def _page_type_for_page(sequence: list[SequenceEntry], index: int) -> str | None:
    if not sequence:
        return None
    if index < len(sequence):
        return sequence[index].page_type
    if sequence[-1].repeat:
        return sequence[-1].page_type
    return None
