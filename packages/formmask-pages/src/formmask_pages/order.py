"""Document-level page sequence alignment.

The previous implementation walked the sequence by page index and could only
expand a repeated *last* entry.  This matcher aligns every page against the
declared sequence with dynamic programming, so repeated entries may occur
anywhere and ``optional`` entries may be skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from formmask_core.config import SequenceEntry
from formmask_core.schemas import PageMatch, PageTemplate

_ALIGN_PRIOR = 0.5
_RULE_BONUS = 1.0
_UNFULFILLED_PENALTY = 2.0


@dataclass
class SequenceAlignment:
    """Page-type assignments produced by the sequence matcher."""

    page_types: dict[int, str] = field(default_factory=dict)
    confidence: dict[int, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def assignment(self, page: int) -> tuple[str | None, float]:
        return self.page_types.get(page), self.confidence.get(page, 0.0)


def align_sequence(
    entries: list[SequenceEntry],
    pages: list[int],
    scores: list[dict[str, float]],
    min_confidence: float = 0.6,
) -> SequenceAlignment:
    """Align ``pages`` against ``entries`` and return page-type assignments.

    ``scores`` is parallel to ``pages`` and maps page type to rule confidence.
    A confident rule match adds a large bonus so explicit rules still win over
    a merely structural sequence placement.
    """
    if not entries or not pages:
        return SequenceAlignment()

    entry_types = [entry.page_type for entry in entries]
    entry_repeat = [entry.repeat for entry in entries]
    entry_optional = [entry.optional for entry in entries]

    def page_score(page_index: int, entry_index: int) -> float:
        page_type = entry_types[entry_index]
        observed = scores[page_index].get(page_type, 0.0)
        bonus = _ALIGN_PRIOR + (_RULE_BONUS if observed >= min_confidence else 0.0)
        return observed + bonus

    @lru_cache(maxsize=None)
    def best(
        page_index: int,
        entry_index: int,
    ) -> tuple[float, tuple[tuple[int, str, float, int], ...]]:
        if page_index >= len(pages):
            remaining = sum(
                1
                for index in range(entry_index, len(entries))
                if not entry_optional[index]
            )
            return (-_UNFULFILLED_PENALTY * remaining, ())

        if entry_index >= len(entries):
            return 0.0, ()

        page = pages[page_index]
        page_type = entry_types[entry_index]

        options: list[tuple[float, tuple[tuple[int, str, float, int], ...]]] = []

        observed = scores[page_index].get(page_type, 0.0)

        # Consume the page for this entry.  A repeated entry may either stay on
        # the same entry or advance to the next one after this page.
        next_entries = [entry_index + 1]
        if entry_repeat[entry_index]:
            next_entries.insert(0, entry_index)
        for next_entry in next_entries:
            tail_score, tail = best(page_index + 1, next_entry)
            options.append(
                (
                    page_score(page_index, entry_index) + tail_score,
                    ((page, page_type, observed, entry_index),) + tail,
                )
            )

        # Skip an optional entry without consuming a page.
        if entry_optional[entry_index]:
            tail_score, tail = best(page_index, entry_index + 1)
            options.append((tail_score, tail))

        best_score, best_path = max(options, key=lambda item: item[0])
        return best_score, best_path

    score, path = best(0, 0)
    del score

    alignment = SequenceAlignment()
    for page, page_type, _observed, _entry_index in path:
        alignment.page_types[page] = page_type
        # Sequence placement is structural (explicit config); observed rule
        # evidence is carried in the candidate list, not used to downgrade it.
        alignment.confidence[page] = 1.0

    assigned_entries = {entry_index for _, _, _, entry_index in path}
    alignment.skipped = [
        entry.page_type
        for index, entry in enumerate(entries)
        if entry.optional and index not in assigned_entries
    ]
    if len(path) < len(pages):
        missing = len(pages) - len(path)
        alignment.warnings.append(
            f"sequence covers {len(path)} of {len(pages)} page(s); "
            f"{missing} page(s) left for rule/layout fallback"
        )
    unfulfilled = [
        entry.page_type
        for index, entry in enumerate(entries)
        if not entry.optional and index not in assigned_entries
    ]
    if unfulfilled:
        alignment.warnings.append(
            "sequence entries not matched: " + ", ".join(dict.fromkeys(unfulfilled))
        )
    if alignment.skipped:
        alignment.warnings.append(
            "optional sequence entries skipped: " + ", ".join(dict.fromkeys(alignment.skipped))
        )
    return alignment


@dataclass
class OrderedRecognizer:
    templates: list[PageTemplate]
    sequence: list[SequenceEntry]

    def align(
        self,
        pages: list[int],
        scores: list[dict[str, float]],
        min_confidence: float = 0.6,
    ) -> SequenceAlignment:
        return align_sequence(
            self.sequence,
            pages,
            scores,
            min_confidence=min_confidence,
        )

    def recognize(self, page: int, text: str) -> PageMatch:
        """Single-page compatibility shim.

        It aligns a synthetic document of ``page`` pages, which matches the old
        index semantics while also expanding mid-sequence repeats.
        """
        pages = list(range(1, page + 1))
        alignment = self.align(pages, [{} for _ in pages])
        page_type, confidence = alignment.assignment(page)
        known = {template.page_type for template in self.templates}
        warnings = list(alignment.warnings)
        if page_type is None:
            if len(self.templates) == 1:
                page_type = self.templates[0].page_type
                warnings.append("sequence exhausted; using the only template")
                confidence = 1.0
            else:
                return PageMatch(
                    page=page,
                    page_type=None,
                    confidence=0.0,
                    method="sequence",
                    warnings=warnings + ["sequence does not define this page"],
                )
        elif page_type not in known:
            warnings.append(f"sequence page type {page_type!r} has no reference page")

        return PageMatch(
            page=page,
            page_type=page_type,
            confidence=confidence if page_type in known else 0.0,
            method="sequence",
            candidates=[{"page_type": page_type, "confidence": confidence, "method": "sequence"}],
            warnings=warnings,
        )
