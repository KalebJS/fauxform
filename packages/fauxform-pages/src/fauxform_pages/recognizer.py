"""Cascade page recognition across a whole document.

Priority: page-map override → text rules → PDF bookmark/page label → visible
heading → sequence alignment → single-template fallback → ORB layout fallback →
unmatched.  A rule match below ``recognition.min_confidence`` is never accepted,
but a matching bookmark can still route the page.  Bookmark and label matches are
case/punctuation-insensitive; bookmark titles may extend the page type
(``Summary - account``), while labels require an exact match unless the page type
is at least four characters long.  Visible headings are matched from the top
band only, so body text cannot route a page; aliases are configured with
``recognition.labels`` and may carry a ``continued``/``cont.`` suffix.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fauxform_core.config import RecognitionConfig
from fauxform_core.schemas import PageMatch, PageTemplate
from fauxform_pages.layout import LayoutRecognizer, best_layout_match
from fauxform_pages.order import OrderedRecognizer
from fauxform_pages.rules import RuleRecognizer

_UNMATCHED_WARNING = (
    "page type could not be determined; add a text rule, bookmark/page label, "
    "sequence entry or page_map override"
)


@dataclass
class PageObservation:
    """Recognition inputs for one target page."""

    page: int
    text: str
    text_source: str = "native"
    ocr_engine: str | None = None
    label: str | None = None
    bookmark: str | None = None
    heading: str | None = None


@dataclass
class RecognitionOutcome:
    """Recognition result for every page in a document."""

    matches: dict[int, PageMatch] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    layout_candidates: dict[int, list[dict[str, Any]]] = field(default_factory=dict)


LayoutScorer = Callable[[int], list[dict[str, Any]]]


def _with_source(match: PageMatch, observation: PageObservation) -> PageMatch:
    match.text_source = observation.text_source
    match.ocr_engine = observation.ocr_engine
    return match


def _normalize_metadata(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _metadata_match(
    page: int,
    templates: list[PageTemplate],
    *,
    label: str | None = None,
    bookmark: str | None = None,
) -> PageMatch | None:
    """Match a PDF bookmark title or page label to a page type.

    Bookmark titles are author-provided outlines (``Summary - account``);
    labels are usually short identifiers (``A-1``).  A label may extend a page
    type (``notes continued``) only when that page type is at least four
    characters long, so short codes still require an exact match.
    """
    sources: list[tuple[str, str, float, bool]] = []
    if bookmark:
        sources.append(("bookmark", bookmark, 0.95, True))
    if label:
        sources.append(("label", label, 0.9, False))

    for method, value, confidence, allow_prefix in sources:
        normalized = _normalize_metadata(value)
        if not normalized:
            continue
        best: tuple[str, float] | None = None
        for template in templates:
            target = _normalize_metadata(template.page_type)
            if not target:
                continue
            prefix_allowed = allow_prefix or (
                method == "label" and len(target) >= 4
            )
            if normalized == target:
                score = confidence
            elif prefix_allowed and normalized.startswith(f"{target} "):
                score = confidence - 0.1
            else:
                continue
            if best is None or score > best[1]:
                best = (template.page_type, score)
        if best is not None:
            page_type, score = best
            return PageMatch(
                page=page,
                page_type=page_type,
                confidence=round(score, 2),
                method=method,
                candidates=[
                    {
                        "page_type": page_type,
                        "confidence": round(score, 2),
                        "method": method,
                    }
                ],
            )
    return None


_CONTINUED_SUFFIXES = {"continued", "cont"}


def _heading_match(
    page: int,
    templates: list[PageTemplate],
    labels: dict[str, list[str]],
    heading: str | None,
) -> PageMatch | None:
    """Match a top-band heading against configured visible aliases.

    ``PageObservation.heading`` contains only the top band (a few lines or the
    top ~20% of the page), so a body-text mention cannot route the page.  A
    heading may extend an alias with ``(continued)``, ``continued`` or
    ``cont.``; generic prefixes score lower than exact aliases.
    """
    if not heading or not labels:
        return None
    lines = [
        normalized
        for normalized in (_normalize_metadata(line) for line in heading.splitlines())
        if normalized
    ]
    if not lines:
        return None

    best: tuple[str, float] | None = None
    for template in templates:
        for alias_value in labels.get(template.page_type, []):
            alias = _normalize_metadata(alias_value)
            if not alias:
                continue
            for line in lines:
                if line == alias:
                    score = 0.85
                elif line.startswith(f"{alias} "):
                    remainder = line[len(alias) + 1 :].strip()
                    token = remainder.split(" ", 1)[0]
                    score = 0.8 if token in _CONTINUED_SUFFIXES else 0.75
                else:
                    continue
                if best is None or score > best[1]:
                    best = (template.page_type, score)
    if best is None:
        return None

    page_type, score = best
    return PageMatch(
        page=page,
        page_type=page_type,
        confidence=round(score, 2),
        method="heading",
        candidates=[
            {
                "page_type": page_type,
                "confidence": round(score, 2),
                "method": "heading",
            }
        ],
    )


def _rule_scores(match: PageMatch) -> dict[str, float]:
    scores: dict[str, float] = {}
    for candidate in match.candidates:
        if candidate.get("method") != "rule":
            continue
        page_type = candidate.get("page_type")
        if page_type is None:
            continue
        scores[str(page_type)] = max(
            scores.get(str(page_type), 0.0),
            float(candidate.get("confidence", 0.0)),
        )
    return scores


def _merge_candidates(primary: list[dict[str, Any]], extra: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    merged: list[dict[str, Any]] = []
    for candidate in list(primary) + list(extra):
        key = (str(candidate.get("page_type")), str(candidate.get("method")))
        if key in seen:
            continue
        seen.add(key)
        merged.append(candidate)
    return merged


def recognize_document(
    observations: list[PageObservation],
    templates: list[PageTemplate],
    recognition: RecognitionConfig,
    layout_scorer: LayoutScorer | None = None,
) -> RecognitionOutcome:
    """Recognize every page in one document.

    ``layout_scorer`` is called lazily for pages that rules and sequence leave
    unresolved.  It receives a page number and returns ranked layout candidate
    dictionaries (see :class:`fauxform_pages.layout.LayoutRecognizer`).
    """
    outcome = RecognitionOutcome()
    if not observations:
        return outcome

    if not templates:
        for observation in observations:
            outcome.matches[observation.page] = _with_source(
                PageMatch(
                    page=observation.page,
                    page_type=None,
                    confidence=0.0,
                    method="unmatched",
                    warnings=["no page templates configured"],
                ),
                observation,
            )
        return outcome

    known_types = {template.page_type for template in templates}

    # 1. Explicit page-map overrides.
    overridden: set[int] = set()
    for observation in observations:
        page_type = recognition.page_map.get(observation.page)
        if page_type is None:
            continue
        if page_type not in known_types:
            outcome.warnings.append(
                f"page {observation.page}: page_map type {page_type!r} has no reference page"
            )
            continue
        overridden.add(observation.page)
        outcome.matches[observation.page] = _with_source(
            PageMatch(
                page=observation.page,
                page_type=page_type,
                confidence=1.0,
                method="override",
                candidates=[
                    {"page_type": page_type, "confidence": 1.0, "method": "override"}
                ],
            ),
            observation,
        )
    for page in sorted(set(recognition.page_map) - {obs.page for obs in observations}):
        outcome.warnings.append(f"page_map refers to page {page}, which is outside the document")

    # 2. Rule candidates for every non-overridden page.
    rule_recognizer = RuleRecognizer(
        templates=templates,
        rules=recognition.rules,
        min_confidence=recognition.min_confidence,
    )
    rule_matches: dict[int, PageMatch] = {}
    metadata_matches: dict[int, PageMatch] = {}
    heading_matches: dict[int, PageMatch] = {}
    for observation in observations:
        if observation.page in overridden:
            continue
        rule_matches[observation.page] = rule_recognizer.recognize(
            observation.page,
            observation.text,
        )
        metadata = _metadata_match(
            observation.page,
            templates,
            label=observation.label,
            bookmark=observation.bookmark,
        )
        if metadata is not None:
            metadata_matches[observation.page] = metadata
        heading = _heading_match(
            observation.page,
            templates,
            recognition.labels,
            observation.heading,
        )
        if heading is not None:
            heading_matches[observation.page] = heading

    # 3. Sequence alignment for non-overridden pages.  Rule confidence is used
    # as boundary evidence, but a confident rule still wins per page below.
    sequence_alignment = None
    if recognition.sequence:
        # Align every page, including overridden ones: overrides replace the
        # page's assigned type afterwards but still consume their structural
        # slot so later pages keep the intended sequence boundaries.
        scores = [
            _rule_scores(rule_matches[observation.page])
            if observation.page in rule_matches
            else {}
            for observation in observations
        ]
        sequence_alignment = OrderedRecognizer(
            templates=templates,
            sequence=recognition.sequence,
        ).align(
            [observation.page for observation in observations],
            scores,
            min_confidence=recognition.min_confidence,
        )
        outcome.warnings.extend(sequence_alignment.warnings)

    # 4. Resolve each page in cascade order.
    for observation in observations:
        if observation.page in overridden:
            continue

        match = rule_matches[observation.page]
        top_rule_type = match.page_type if match.confidence >= recognition.min_confidence else None

        if top_rule_type is not None:
            resolved = match
            if sequence_alignment is not None:
                assigned, _ = sequence_alignment.assignment(observation.page)
                if assigned is not None and assigned != top_rule_type:
                    resolved.warnings.append(
                        f"rule {top_rule_type!r} overrides sequence assignment {assigned!r}"
                    )
                if assigned == top_rule_type:
                    resolved.candidates = _merge_candidates(
                        resolved.candidates,
                        [
                            {
                                "page_type": assigned,
                                "confidence": sequence_alignment.confidence.get(observation.page, 0.0),
                                "method": "sequence",
                            }
                        ],
                    )
            outcome.matches[observation.page] = _with_source(resolved, observation)
            continue

        metadata = metadata_matches.get(observation.page)
        if metadata is not None:
            if sequence_alignment is not None:
                assigned, _ = sequence_alignment.assignment(observation.page)
                if assigned is not None and assigned != metadata.page_type:
                    metadata.warnings.append(
                        f"{metadata.method} {metadata.page_type!r} overrides "
                        f"sequence assignment {assigned!r}"
                    )
            metadata.candidates = _merge_candidates(metadata.candidates, match.candidates)
            outcome.matches[observation.page] = _with_source(metadata, observation)
            continue

        heading = heading_matches.get(observation.page)
        if heading is not None:
            if sequence_alignment is not None:
                assigned, _ = sequence_alignment.assignment(observation.page)
                if assigned is not None and assigned != heading.page_type:
                    heading.warnings.append(
                        f"heading {heading.page_type!r} overrides "
                        f"sequence assignment {assigned!r}"
                    )
            heading.candidates = _merge_candidates(heading.candidates, match.candidates)
            outcome.matches[observation.page] = _with_source(heading, observation)
            continue

        if sequence_alignment is not None:
            assigned, confidence = sequence_alignment.assignment(observation.page)
            if assigned is not None:
                if assigned not in known_types:
                    outcome.warnings.append(
                        f"page {observation.page}: sequence type {assigned!r} has no reference page"
                    )
                else:
                    outcome.matches[observation.page] = _with_source(
                        PageMatch(
                            page=observation.page,
                            page_type=assigned,
                            confidence=confidence,
                            method="sequence",
                            candidates=_merge_candidates(
                                [
                                    {
                                        "page_type": assigned,
                                        "confidence": confidence,
                                        "method": "sequence",
                                    }
                                ],
                                match.candidates,
                            ),
                            warnings=[
                                warning
                                for warning in match.warnings
                                if warning != "no recognition rule matched"
                            ],
                        ),
                        observation,
                    )
                    continue

        if len(templates) == 1:
            template = templates[0]
            outcome.matches[observation.page] = _with_source(
                PageMatch(
                    page=observation.page,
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
                ),
                observation,
            )
            continue

        if recognition.layout_fallback and layout_scorer is not None:
            candidates = layout_scorer(observation.page) or []
            outcome.layout_candidates[observation.page] = candidates
            layout_match = best_layout_match(
                candidates,
                recognition.min_confidence,
                page=observation.page,
            )
            layout_match.candidates = _merge_candidates(
                layout_match.candidates,
                match.candidates,
            )
            if layout_match.page_type is not None:
                outcome.matches[observation.page] = _with_source(layout_match, observation)
                continue
            match.candidates = _merge_candidates(match.candidates, layout_match.candidates)
            match.warnings.extend(layout_match.warnings)

        outcome.matches[observation.page] = _with_source(
            PageMatch(
                page=observation.page,
                page_type=None,
                confidence=0.0,
                method="unmatched",
                candidates=list(match.candidates),
                warnings=_merge_warnings(match.warnings, [_UNMATCHED_WARNING]),
            ),
            observation,
        )

    outcome.warnings = _dedupe(outcome.warnings)
    return outcome


def _merge_warnings(*groups: list[str]) -> list[str]:
    return _dedupe([warning for group in groups for warning in group])


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def recognize_page(
    page: int,
    text: str,
    templates: list[PageTemplate],
    recognition: RecognitionConfig,
    *,
    label: str | None = None,
    bookmark: str | None = None,
    heading: str | None = None,
) -> PageMatch:
    """Recognize one page without document context.

    This keeps the historical CLI/stage behavior and is used by callers that
    only have one page open.  ``recognize_document`` is preferred when the
    whole document is available.
    """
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

    metadata_match = _metadata_match(
        page,
        templates,
        label=label,
        bookmark=bookmark,
    )
    if metadata_match is not None:
        metadata_match.candidates = _merge_candidates(
            metadata_match.candidates,
            rule_match.candidates,
        )
        return metadata_match

    heading_match = _heading_match(
        page,
        templates,
        recognition.labels,
        heading,
    )
    if heading_match is not None:
        heading_match.candidates = _merge_candidates(
            heading_match.candidates,
            rule_match.candidates,
        )
        return heading_match

    sequence_candidates: list[dict[str, Any]] = []
    sequence_warnings: list[str] = []
    if recognition.sequence:
        ordered = OrderedRecognizer(
            templates=templates,
            sequence=recognition.sequence,
        ).recognize(page, text)
        sequence_candidates = list(ordered.candidates)
        sequence_warnings = list(ordered.warnings)
        if ordered.page_type is not None:
            ordered.warnings = sequence_warnings + [
                warning
                for warning in rule_match.warnings
                if warning != "no recognition rule matched"
            ]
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
            warnings=list(sequence_warnings),
        )

    # Below-threshold rule evidence is reported for review, but it must not
    # assign a page type: one weak phrase is not enough to pick a template.
    return PageMatch(
        page=page,
        page_type=None,
        confidence=0.0,
        method="unmatched",
        candidates=_merge_candidates(rule_match.candidates, sequence_candidates),
        warnings=_merge_warnings(
            rule_match.warnings,
            sequence_warnings,
            [_UNMATCHED_WARNING],
        ),
    )


__all__ = [
    "LayoutRecognizer",
    "LayoutScorer",
    "PageObservation",
    "RecognitionOutcome",
    "recognize_document",
    "recognize_page",
]
