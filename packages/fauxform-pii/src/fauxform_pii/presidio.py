"""Optional local Presidio detector."""

from __future__ import annotations

from typing import Any, Sequence

from fauxform_core.schemas import PiiCandidate
from fauxform_pii.boxes import span_key, text_span_box
from fauxform_pii.errors import MissingDependency

# Presidio entity types mapped to fauxform PII types.  The last three are
# redaction-only: acceptance writes a blank field instead of a replacement.
ENTITY_PII_TYPES: dict[str, str] = {
    "EMAIL_ADDRESS": "email",
    "PHONE_NUMBER": "phone",
    "US_SSN": "ssn",
    "CREDIT_CARD": "account",
    "US_BANK_NUMBER": "account",
    "IBAN_CODE": "account",
    "DATE_TIME": "date",
    "PERSON": "person",
    # Redaction does not need a generator mapping, so broader entities are safe.
    "LOCATION": "location",
    "ORG": "org",
    "NRP": "nrp",
}


class PresidioDetector:
    """Detect PII with the optional local Presidio analyzer.

    Presidio is never downloaded at runtime.  Install the optional extra plus
    a local spaCy model, or inject a configured analyzer for tests.
    """

    name = "presidio"

    def __init__(
        self,
        *,
        language: str = "en",
        entities: Sequence[str] | None = None,
        score_threshold: float = 0.4,
        model: str | None = None,
        analyzer: Any | None = None,
    ) -> None:
        self.language = language
        self.entities = list(entities) if entities is not None else list(ENTITY_PII_TYPES)
        self.score_threshold = float(score_threshold)
        if analyzer is not None:
            self._analyzer = analyzer
            return

        try:
            from presidio_analyzer import AnalyzerEngine
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise MissingDependency(
                "Presidio is not installed; install fauxform-pii[presidio]"
            ) from exc

        try:
            if model:
                from presidio_analyzer.nlp_engine import NlpEngineProvider

                provider = NlpEngineProvider(
                    nlp_configuration={
                        "nlp_engine_name": "spacy",
                        "models": [
                            {"lang_code": language, "model_name": model},
                        ],
                    }
                )
                nlp_engine = provider.create_engine()
                self._analyzer = AnalyzerEngine(
                    nlp_engine=nlp_engine,
                    supported_languages=[language],
                )
            else:
                self._analyzer = AnalyzerEngine()
        except Exception as exc:  # pragma: no cover - depends on local models
            raise MissingDependency(
                "Presidio could not start; install a spaCy model such as "
                "en_core_web_lg (or pass model=) and retry: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
        words: Sequence[Any] | None = None,
    ) -> list[PiiCandidate]:
        if not text.strip():
            return []
        results = self._analyzer.analyze(
            text=text,
            language=self.language,
            entities=self.entities,
            score_threshold=self.score_threshold,
        )

        matches: list[tuple[int, int, str, float]] = []
        for result in results:
            start = int(getattr(result, "start", 0))
            end = int(getattr(result, "end", 0))
            entity_type = str(getattr(result, "entity_type", ""))
            score = float(getattr(result, "score", 0.0))
            if end <= start or start < 0 or end > len(text):
                continue
            matches.append((start, end, entity_type, score))

        matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
        candidates: list[PiiCandidate] = []
        occupied: list[tuple[int, int]] = []
        seen: set[tuple[int, int, str]] = set()
        occurrences: dict[str, int] = {}
        for start, end, entity_type, score in matches:
            key = (start, end, entity_type)
            if key in seen:
                continue
            seen.add(key)
            span = text[start:end]
            span_id = span_key(span)
            occurrence = occurrences.get(span_id, 0)
            occurrences[span_id] = occurrence + 1
            if any(start < used_end and end > used_start for used_start, used_end in occupied):
                continue
            occupied.append((start, end))
            candidates.append(
                PiiCandidate(
                    page=page,
                    page_type=page_type,
                    text=span,
                    pii_type=ENTITY_PII_TYPES.get(entity_type, entity_type.lower()),
                    confidence=score,
                    box=(
                        text_span_box(words, span, occurrence=occurrence)
                        if words
                        else []
                    ),
                    source=self.name,
                )
            )
        return candidates


__all__ = ["ENTITY_PII_TYPES", "PresidioDetector"]
