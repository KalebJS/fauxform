"""Map detected text spans back to OCR word boxes."""

from __future__ import annotations

import re
from typing import Any, Sequence

_WHITESPACE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    """Strip whitespace so wrapped lines and word gaps still compare."""
    return _WHITESPACE.sub("", str(text or ""))


def _word_text_box(word: Any) -> tuple[str, list[float]]:
    """Accept ``(text, box)`` tuples and objects with ``text``/``box``."""
    if isinstance(word, (tuple, list)) and len(word) >= 2:
        text, box = word[0], word[1]
    else:
        text = getattr(word, "text", "")
        box = getattr(word, "box", [])
    if not isinstance(text, str):
        text = str(text or "")
    try:
        values = [float(value) for value in box]
    except (TypeError, ValueError):
        return text, []
    if len(values) != 4:
        return text, []
    return text, values


def span_key(text: str) -> str:
    """Return the occurrence-counting key for a detected span.

    Detectors count equal keys in document order so duplicate values (two
    identical account numbers) map to their own word boxes instead of
    collapsing onto the first occurrence.  Detection is case-insensitive, so
    the key is too; otherwise mixed-case duplicates would each restart at zero.
    """
    return _normalize(text).lower()


def _nth_index(haystack: str, needle: str, occurrence: int) -> int:
    """Return the ``occurrence``-th (0-based) non-overlapping match, or -1."""
    if occurrence < 0:
        return -1
    start = 0
    index = -1
    for _ in range(occurrence + 1):
        index = haystack.find(needle, start)
        if index < 0:
            return -1
        start = index + len(needle)
    return index


def text_span_box(
    words: Sequence[Any],
    text: str,
    *,
    occurrence: int = 0,
) -> list[float]:
    """Return the union of word boxes that cover ``text``.

    Whitespace is ignored when matching, so a candidate that wraps across
    lines still maps.  Word punctuation is allowed to extend the candidate
    (``"alice@example.com,"`` covers ``"alice@example.com"``).  ``occurrence``
    selects which identical span to map (0 is the first) so duplicate values
    do not all resolve to the first box.  Returns an empty list when the span
    cannot be located.
    """
    needle = _normalize(text)
    if not needle:
        return []

    stream: list[str] = []
    spans: list[tuple[int, int, list[float]]] = []
    for word in words or []:
        word_text, box = _word_text_box(word)
        normalized = _normalize(word_text)
        if not normalized or not box:
            continue
        start = len(stream)
        stream.extend(normalized)
        spans.append((start, len(stream), box))
    if not spans:
        return []

    haystack = "".join(stream)
    index = _nth_index(haystack.lower(), needle.lower(), occurrence)
    if index < 0:
        return []
    end = index + len(needle)

    boxes = [
        box for span_start, span_end, box in spans if span_start < end and span_end > index
    ]
    if not boxes:
        return []
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


__all__ = ["span_key", "text_span_box"]
