"""Optional local Presidio detector."""

from __future__ import annotations

from formmask_core.schemas import PiiCandidate


class PresidioDetector:
    name = "presidio"

    def __init__(self) -> None:
        try:
            from presidio_analyzer import AnalyzerEngine  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "Presidio is not installed; install formmask-pii[presidio]"
            ) from exc
        raise NotImplementedError(
            "Presidio detection is scaffolded; regex detection is available now"
        )

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
    ) -> list[PiiCandidate]:
        raise NotImplementedError
