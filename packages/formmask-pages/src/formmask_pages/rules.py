"""Deterministic text and regex page rules."""

from __future__ import annotations

import re
from dataclasses import dataclass

from formmask_core.config import RecognitionRule
from formmask_core.schemas import PageMatch, PageTemplate


@dataclass
class RuleRecognizer:
    templates: list[PageTemplate]
    rules: list[RecognitionRule]
    min_confidence: float = 0.0

    def recognize(self, page: int, text: str) -> PageMatch:
        candidates = []
        for template in self.templates:
            rule = next(
                (candidate for candidate in self.rules if candidate.page_type == template.page_type),
                None,
            )
            if rule is None:
                continue
            confidence = _score_rule(rule, text)
            if confidence > 0:
                candidates.append(
                    {
                        "page_type": template.page_type,
                        "confidence": confidence,
                        "method": "rule",
                    }
                )

        candidates.sort(key=lambda item: item["confidence"], reverse=True)
        if not candidates:
            return PageMatch(
                page=page,
                page_type=None,
                confidence=0.0,
                method="rule",
                warnings=["no recognition rule matched"],
            )

        best = candidates[0]
        warnings = []
        if best["confidence"] < self.min_confidence:
            warnings.append(
                f"best rule confidence {best['confidence']:.2f} "
                f"is below {self.min_confidence:.2f}"
            )
        return PageMatch(
            page=page,
            page_type=str(best["page_type"]),
            confidence=float(best["confidence"]),
            method="rule",
            candidates=candidates,
            warnings=warnings,
        )


def _score_rule(rule: RecognitionRule, text: str) -> float:
    haystack = text.casefold()

    if any(phrase.casefold() in haystack for phrase in rule.text_none):
        return 0.0
    if rule.text_all and not all(phrase.casefold() in haystack for phrase in rule.text_all):
        return 0.0

    signals = len(rule.text_any) + len(rule.regex) + (1 if rule.text_all else 0)
    if signals == 0:
        return 0.0

    hits = 1 if rule.text_all else 0
    hits += sum(1 for phrase in rule.text_any if phrase.casefold() in haystack)
    for pattern in rule.regex:
        try:
            if re.search(pattern, text, flags=re.IGNORECASE):
                hits += 1
        except re.error as exc:
            raise ValueError(
                f"invalid regex {pattern!r} in rule for {rule.page_type!r}: {exc}"
            ) from exc

    return min(1.0, hits / signals)
