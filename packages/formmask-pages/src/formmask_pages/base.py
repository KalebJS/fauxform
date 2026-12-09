"""Protocol for page recognizers."""

from __future__ import annotations

from typing import Protocol

from formmask_core.schemas import PageMatch


class PageRecognizer(Protocol):
    def recognize(self, page: int, text: str) -> PageMatch: ...
