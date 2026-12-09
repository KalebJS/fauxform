"""Choose a page type from rules, sequence, or the single-template fallback."""

from __future__ import annotations

from formmask_core.config import RecognitionConfig
from formmask_core.schemas import PageMatch, PageTemplate
from formmask_pages.order import OrderedRecognizer
from formmask_pages.rules import RuleRecognizer


def recognize_page(
    page: int,
    text: str,
    templates: list[PageTemplate],
    recognition: RecognitionConfig,
) -> PageMatch:
    if not templates:
        return PageMatch(
            page=page,
            page_type=None,
            confidence=0.0,
            method="unmatched",
            warnings=["no page templates configured"],
        )

    rule_match = RuleRecognizer(
        templates=templates,
        rules=recognition.rules,
        min_confidence=recognition.min_confidence,
    ).recognize(page, text)

    if (
        rule_match.page_type is not None
        and rule_match.confidence >= recognition.min_confidence
    ):
        return rule_match

    if recognition.sequence:
        ordered = OrderedRecognizer(
            templates=templates,
            sequence=recognition.sequence,
        ).recognize(page, text)
        if ordered.page_type is not None:
            ordered.warnings = list(ordered.warnings) + list(rule_match.warnings)
            if rule_match.candidates:
                ordered.candidates = rule_match.candidates + [
                    {
                        "page_type": ordered.page_type,
                        "confidence": ordered.confidence,
                        "method": "sequence",
                    }
                ]
            return ordered

    if len(templates) == 1:
        template = templates[0]
        return PageMatch(
            page=page,
            page_type=template.page_type,
            confidence=1.0,
            method="single-template",
            candidates=[
                {
                    "page_type": template.page_type,
                    "confidence": 1.0,
                    "method": "single-template",
                }
            ],
        )

    if rule_match.page_type is not None:
        return rule_match

    return PageMatch(
        page=page,
        page_type=None,
        confidence=0.0,
        method="unmatched",
        warnings=["page type could not be determined"],
    )
