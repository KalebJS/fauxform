"""Form-label-aware PII detection.

A generic detector cannot tell that ``4B`` is an apartment number or that
``Portland`` is a city.  Forms carry that context in their labels, so this
detector pairs each known label with the value words directly below it (or to
its right for inline layouts) and validates the value before emitting a
candidate.

``FormsDetector`` combines this label pass with :class:`RegexDetector` and
de-duplicates overlapping spans.  Nothing here infers a value that is not
backed by a label or a structured regex.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import median
from typing import Any, Iterable, Sequence

from formmask_core.schemas import PiiCandidate
from formmask_pii.boxes import _word_text_box
from formmask_pii.regex import RegexDetector

_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_PHONE_RE = re.compile(r"^(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}$")
_DATE_RE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
_SSN_RE = re.compile(r"^\d{9}$")
_ZIP_RE = re.compile(r"^\d{5}(?:-\d{4})?$")
_STATE_RE = re.compile(r"^[A-Z]{2}$")
_INITIAL_RE = re.compile(r"^[A-Za-z]\.?$")
_APT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,5}$")
_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 -]{3,}$")
_CITY_STATE_ZIP_RE = re.compile(r"^.+,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?$")
_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'’.-]*$")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "been",
    "by",
    "for",
    "from",
    "if",
    "in",
    "is",
    "it",
    "its",
    "no",
    "not",
    "of",
    "on",
    "or",
    "that",
    "the",
    "these",
    "this",
    "those",
    "to",
    "was",
    "were",
    "with",
    "yes",
}
_STREET_SUFFIX_RE = re.compile(
    r"\b(?:street|st|road|rd|avenue|ave|boulevard|blvd|lane|ln|drive|dr|"
    r"court|ct|way|place|pl|terrace|ter|highway|hwy|circle|cir|parkway|pkwy)"
    r"\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Word:
    text: str
    box: tuple[float, float, float, float]

    @property
    def x0(self) -> float:
        return self.box[0]

    @property
    def y0(self) -> float:
        return self.box[1]

    @property
    def x1(self) -> float:
        return self.box[2]

    @property
    def y1(self) -> float:
        return self.box[3]

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class _Line:
    words: list[_Word]
    cy: float

    @property
    def top(self) -> float:
        return min(word.y0 for word in self.words)

    @property
    def bottom(self) -> float:
        return max(word.y1 for word in self.words)

    @property
    def left(self) -> float:
        return min(word.x0 for word in self.words)

    @property
    def right(self) -> float:
        return max(word.x1 for word in self.words)

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


@dataclass(frozen=True)
class _Label:
    pattern: re.Pattern[str]
    pii_type: str
    priority: int = 0


@dataclass(frozen=True)
class _LabelMatch:
    pii_type: str
    priority: int
    start: int
    end: int
    x0: float
    x1: float


def _label(pattern: str, pii_type: str, priority: int = 0) -> _Label:
    return _Label(re.compile(pattern, re.IGNORECASE), pii_type, priority)


# Specific certification labels come first: they overlap the generic
# "Last Name"/"Address" patterns and must win the overlap filter.
_LABELS: tuple[_Label, ...] = (
    _label(
        r"last\s+name\s*,?\s*first\s+name\s+and\s+title\s+of\s+employer\s+or"
        r"\s+authorized\s+representative",
        "person",
        100,
    ),
    _label(
        r"signature\s+of\s+employer\s+or\s+authorized\s+representative",
        "person",
        100,
    ),
    _label(r"signature\s+of\s+employee", "person", 100),
    _label(
        r"employer['’]s?\s+business\s+or\s+organization\s+address.*",
        "address",
        100,
    ),
    _label(
        r"employer['’]s?\s+business\s+or\s+organization\s+name",
        "company",
        100,
    ),
    _label(
        r"name\s+of\s+employer\s+or\s+authorized\s+representative",
        "person",
        100,
    ),
    _label(
        r"(?:preparer|translator).*?last\s+name.*",
        "last_name",
        90,
    ),
    _label(r"signature\s+of\s+preparer\s+or\s+translator", "person", 90),
    _label(r"\bprepared\s+by", "person", 15),
    _label(r"\bauthorized\s+signer", "person", 15),
    # Bare "Signature" is common on freeform notes.  The longer signature
    # labels above win the overlap filter when the line names who signs.
    _label(r"signature\b", "person", 10),
    _label(r"last\s+name(?:\s*\([^)]*\))?", "last_name", 20),
    _label(r"first\s+name(?:\s*\([^)]*\))?", "first_name", 20),
    _label(r"middle\s+initial(?:\s*\([^)]*\))?", "middle_initial", 20),
    _label(
        r"other\s+last\s+names?(?:\s+used)?(?:\s*\([^)]*\))?",
        "last_name",
        19,
    ),
    _label(r"name\s+of\s+entity\s*/\s*individual", "person", 50),
    _label(
        r"business\s+name(?:\s*/\s*disregarded\s+entity\s+name)?",
        "company",
        50,
    ),
    _label(
        r"city(?:\s+or\s+town)?\s*,\s*state\s*,?\s*(?:and\s+)?zip(?:\s+code)?",
        "city_state_zip",
        50,
    ),
    _label(
        r"city\s*,\s*state\s*,?\s*(?:and\s+)?zip(?:\s+code)?",
        "city_state_zip",
        50,
    ),
    _label(r"address(?:\s*\([^)]*\))?", "address", 5),
    _label(r"apt\.?\s*(?:number|no\.?)?(?:\s*\([^)]*\))?", "apt", 15),
    _label(r"city(?:\s+or\s+town)?", "city", 15),
    _label(r"state(?:\s+or\s+province)?", "state", 15),
    _label(r"zip(?:\s+code)?", "zip", 15),
    _label(r"(?:u\.?s\.?\s+)?social\s+security(?:\s+number)?", "ssn", 20),
    _label(r"date\s+of\s+birth(?:\s*\([^)]*\))?", "date", 20),
    _label(r"date\s+of\s+rehire(?:\s*\([^)]*\))?", "date", 20),
    _label(r"date\s*\(mm/dd/yyyy\)", "date", 12),
    _label(r"\bdate\s*:", "date", 12),
    _label(r"today['’]s\s+date(?:\s*\([^)]*\))?", "date", 12),
    _label(r"expiration\s+date(?:\s*\([^)]*\))?", "date", 12),
    _label(r"e-?mail(?:\s+address)?", "email", 20),
    _label(r"telephone(?:\s+number)?", "phone", 20),
    _label(r"phone(?:\s+number)?", "phone", 20),
    _label(r"printed\s+name", "person", 15),
    _label(r"holder\s+name", "person", 15),
    _label(r"document\s+number(?:\s*\([^)]*\))?", "account", 15),
    _label(r"(?:uscis\s+)?a-?number", "account", 15),
    _label(r"form\s+i-?94\s+admission\s+number", "account", 15),
    _label(r"foreign\s+passport\s+number", "account", 15),
)


def _as_word(value: Any) -> _Word | None:
    text, box = _word_text_box(value)
    if not text.strip() or len(box) != 4:
        return None
    return _Word(str(text), (float(box[0]), float(box[1]), float(box[2]), float(box[3])))


def _cluster_lines(words: Sequence[Any]) -> list[_Line]:
    items = [word for word in (_as_word(value) for value in words) if word is not None]
    if not items:
        return []
    heights = [word.y1 - word.y0 for word in items if word.y1 > word.y0]
    tolerance = max(2.0, (median(heights) if heights else 12.0) * 0.6)
    lines: list[_Line] = []
    for word in sorted(items, key=lambda item: (item.cy, item.cx)):
        target = next(
            (line for line in lines if abs(line.cy - word.cy) <= tolerance),
            None,
        )
        if target is None:
            lines.append(_Line([word], word.cy))
        else:
            target.words.append(word)
            target.cy = sum(item.cy for item in target.words) / len(target.words)
    for line in lines:
        line.words.sort(key=lambda word: word.x0)
    lines.sort(key=lambda line: (line.cy, line.left))
    return lines


def _char_offsets(line: _Line) -> list[tuple[int, int]]:
    offsets: list[tuple[int, int]] = []
    cursor = 0
    for word in line.words:
        offsets.append((cursor, cursor + len(word.text)))
        cursor += len(word.text) + 1
    return offsets


def _match_x_range(
    line: _Line,
    offsets: list[tuple[int, int]],
    start: int,
    end: int,
) -> tuple[float, float]:
    boxes = [
        word.box
        for word, (word_start, word_end) in zip(line.words, offsets)
        if word_end > start and word_start < end
    ]
    return (
        min(box[0] for box in boxes),
        max(box[2] for box in boxes),
    )


def _line_labels(line: _Line) -> list[_LabelMatch]:
    text = line.text
    offsets = _char_offsets(line)
    matches: list[_LabelMatch] = []
    for label in _LABELS:
        for match in label.pattern.finditer(text):
            if match.end() <= match.start():
                continue
            x0, x1 = _match_x_range(line, offsets, match.start(), match.end())
            matches.append(
                _LabelMatch(
                    pii_type=label.pii_type,
                    priority=label.priority,
                    start=match.start(),
                    end=match.end(),
                    x0=x0,
                    x1=x1,
                )
            )

    # Prefer longer labels: a specific phrase such as
    # "Address (number, street, and apt. or suite no.)" contains "apt." and
    # must win over the shorter generic label inside it.  Priority breaks
    # ties between equally long matches.
    matches.sort(key=lambda item: (-(item.end - item.start), -item.priority))
    accepted: list[_LabelMatch] = []
    for match in matches:
        if any(
            match.start < other.end and match.end > other.start
            for other in accepted
        ):
            continue
        accepted.append(match)
    accepted.sort(key=lambda item: item.x0)
    return accepted


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().strip(",;:")


def _looks_like_label(text: str) -> bool:
    """Return True when the value is mostly a label phrase.

    Substring labels are common inside real values ("123 State Street"), so
    require the match to start at the beginning and cover most of the value.
    """
    length = len(text)
    if not length:
        return False
    for label in _LABELS:
        for match in label.pattern.finditer(text):
            if match.start() <= 1 and (match.end() - match.start()) / length >= 0.6:
                return True
    return False


def _title_case_value(text: str) -> bool:
    words = [word for word in re.split(r"\s+", text) if word]
    if not words:
        return False
    for word in words:
        token = word.strip(".,;:()")
        if not token:
            continue
        if not _WORD_RE.match(token):
            return False
        if token.isupper() and len(token) <= 4:
            continue
        if not token[0].isupper():
            return False
    return True


def _has_content_word(text: str) -> bool:
    tokens = [
        word.strip(".,;:()").casefold()
        for word in text.split()
        if word.strip(".,;:()")
    ]
    return any(token not in _STOPWORDS for token in tokens)


def _valid_value(pii_type: str, text: str) -> bool:
    value = _clean(text)
    if not value or _looks_like_label(value):
        return False
    if pii_type == "email":
        return bool(_EMAIL_RE.match(value))
    if pii_type == "phone":
        return bool(_PHONE_RE.match(value))
    if pii_type == "date":
        return bool(_DATE_RE.match(value))
    if pii_type == "ssn":
        return bool(_SSN_RE.match(re.sub(r"[\s-]", "", value)))
    if pii_type == "zip":
        return bool(_ZIP_RE.match(value))
    if pii_type == "state":
        return bool(_STATE_RE.match(value))
    if pii_type == "account":
        return bool(_ACCOUNT_RE.match(value)) and any(
            char.isdigit() for char in value
        )
    if pii_type == "city_state_zip":
        return bool(_CITY_STATE_ZIP_RE.match(value))
    if pii_type == "middle_initial":
        return bool(_INITIAL_RE.match(value))
    if pii_type == "apt":
        return bool(_APT_RE.match(value)) and (
            any(char.isdigit() for char in value) or value.isupper()
        )
    if pii_type in {"person", "first_name", "last_name", "city", "company"}:
        if len(value.split()) > (6 if pii_type == "company" else 5):
            return False
        return _has_content_word(value) and _title_case_value(value)
    if pii_type == "address":
        if len(value.split()) > 12:
            return False
        if _STREET_SUFFIX_RE.search(value):
            return any(char.isdigit() for char in value) or _title_case_value(value)
        if not any(char.isdigit() for char in value):
            return False
        tokens = value.split()
        return (
            len(tokens) >= 2
            and tokens[0].isdigit()
            and tokens[1][:1].isupper()
        )
    return False


def _confidence(pii_type: str, value: str) -> float:
    if pii_type in {"email", "phone", "date", "ssn", "zip", "state", "account"}:
        return 0.85
    if pii_type == "city_state_zip":
        return 0.8
    if pii_type == "middle_initial":
        return 0.8
    if pii_type == "address":
        return 0.75 if any(char.isdigit() for char in value) else 0.6
    if pii_type in {"person", "first_name", "last_name"}:
        return 0.75
    return 0.7


def _box_union(words: Sequence[_Word]) -> list[float]:
    return [
        min(word.x0 for word in words),
        min(word.y0 for word in words),
        max(word.x1 for word in words),
        max(word.y1 for word in words),
    ]


def _first_cluster(words: Sequence[_Word], max_gap: float) -> list[_Word]:
    """Return the first contiguous run of words.

    Forms often put unrelated prose to the right of a value.  A large
    horizontal gap means the value has ended.
    """
    ordered = sorted(words, key=lambda word: word.x0)
    if not ordered:
        return []
    cluster = [ordered[0]]
    for word in ordered[1:]:
        if word.x0 - cluster[-1].x1 > max_gap:
            break
        cluster.append(word)
    return cluster


def _value_words_below(
    next_line: _Line,
    left: float,
    right: float,
    max_gap: float,
) -> list[_Word]:
    words = [
        word
        for word in next_line.words
        if left <= word.cx <= right and word.text.strip()
    ]
    return _first_cluster(words, max_gap)


def _value_words_same_line(
    line: _Line,
    match: _LabelMatch,
    next_label_x: float | None,
    gap: float,
    max_gap: float,
) -> list[_Word]:
    start = match.x1 + gap
    end = next_label_x if next_label_x is not None else float("inf")
    words = [
        word
        for word in line.words
        if start <= word.cx <= end and word.text.strip()
    ]
    return _first_cluster(words, max_gap)


def _column_bounds(
    label: _LabelMatch,
    previous: _LabelMatch | None,
    following: _LabelMatch | None,
    page_left: float,
    page_right: float,
    margin: float,
) -> tuple[float, float]:
    left = (
        (previous.x1 + label.x0) / 2
        if previous is not None
        else max(page_left - margin, label.x0 - margin)
    )
    right = (
        (label.x1 + following.x0) / 2
        if following is not None
        else page_right
    )
    if right <= left:
        left = label.x0 - margin
        right = label.x1 + margin
    return left, right


def _line_is_labels(line: _Line, labels: Sequence[_LabelMatch]) -> bool:
    """Return True when a line is covered mostly by label text."""
    if not labels:
        return False
    intervals = sorted((label.start, label.end) for label in labels)
    merged: list[list[int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    covered = sum(end - start for start, end in merged)
    return covered / max(1, len(line.text)) >= 0.6


def _candidates_for_line(
    lines: list[_Line],
    line_labels: list[list[_LabelMatch]],
    index: int,
    *,
    page: int,
    page_type: str | None,
    page_left: float,
    page_right: float,
    margin: float,
    line_gap: float,
    word_gap: float,
    max_scan: int,
) -> list[PiiCandidate]:
    line = lines[index]
    labels = line_labels[index]
    if not labels:
        return []

    candidates: list[PiiCandidate] = []
    for position, label in enumerate(labels):
        previous = labels[position - 1] if position else None
        following = labels[position + 1] if position + 1 < len(labels) else None
        left, right = _column_bounds(
            label,
            previous,
            following,
            page_left,
            page_right,
            margin,
        )
        text = ""
        words: list[_Word] = []
        # Prefer an inline value on the label's own line ("Holder name:
        # Kaleb Smith").  Only scan below when that value is absent or invalid,
        # so the next field's label cannot be mistaken for this label's value.
        words = _value_words_same_line(
            line,
            label,
            following.x0 if following is not None else None,
            margin,
            word_gap,
        )
        text = _clean(" ".join(word.text for word in words))
        if not _valid_value(label.pii_type, text):
            words = []
            text = ""
        # Labels sometimes wrap onto a second line ("Name of
        # entity/individual. An entry is required...").  Scan a few following
        # lines and stop at the first value that validates for this type.
        # Lines that carry labels are never values.
        if not words:
            for offset in range(1, max_scan + 1):
                if index + offset >= len(lines):
                    break
                candidate_line = lines[index + offset]
                if candidate_line.top - line.bottom > line_gap:
                    break
                if _line_is_labels(
                    candidate_line, line_labels[index + offset]
                ):
                    continue
                candidate_words = _value_words_below(
                    candidate_line, left, right, word_gap
                )
                if not candidate_words:
                    continue
                candidate_text = _clean(
                    " ".join(word.text for word in candidate_words)
                )
                if _valid_value(label.pii_type, candidate_text):
                    words = candidate_words
                    text = candidate_text
                    break
        if not words:
            continue
        candidates.append(
            PiiCandidate(
                page=page,
                page_type=page_type,
                text=text,
                pii_type=label.pii_type,
                confidence=_confidence(label.pii_type, text),
                box=_box_union(words),
                source="forms",
                label=_clean(line.text[label.start : label.end]),
            )
        )
    return candidates


def detect_labeled_values(
    words: Sequence[Any] | None,
    *,
    page: int,
    page_type: str | None = None,
) -> list[PiiCandidate]:
    """Return candidates backed by a form label and its adjacent value."""
    if not words:
        return []
    lines = _cluster_lines(words)
    if not lines:
        return []
    heights = [
        word.y1 - word.y0 for line in lines for word in line.words if word.y1 > word.y0
    ]
    median_height = median(heights) if heights else 12.0
    margin = max(3.0, median_height * 0.5)
    page_left = min(line.left for line in lines)
    page_right = max(line.right for line in lines)
    line_gap = max(24.0, median_height * 3.5)
    word_gap = max(12.0, median_height * 2.5)
    line_labels = [_line_labels(line) for line in lines]
    candidates: list[PiiCandidate] = []
    for index in range(len(lines)):
        candidates.extend(
            _candidates_for_line(
                lines,
                line_labels,
                index,
                page=page,
                page_type=page_type,
                page_left=page_left,
                page_right=page_right,
                margin=margin,
                line_gap=line_gap,
                word_gap=word_gap,
                max_scan=3,
            )
        )
    return candidates


def _intersection(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != 4 or len(b) != 4:
        return 0.0
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return width * height if width > 0 and height > 0 else 0.0


def _area(box: Sequence[float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _overlap_ratio(a: Sequence[float], b: Sequence[float]) -> float:
    smaller = min(_area(a), _area(b))
    return _intersection(a, b) / smaller if smaller else 0.0


def _contains(outer: Sequence[float], inner: Sequence[float]) -> bool:
    return _overlap_ratio(outer, inner) >= 0.9


def _merge_candidates(
    regex: Iterable[PiiCandidate],
    labeled: Iterable[PiiCandidate],
) -> list[PiiCandidate]:
    merged = list(regex)
    broad_types = {"address", "person", "company"}
    for candidate in labeled:
        drop: set[int] = set()
        keep = True
        for index, existing in enumerate(merged):
            if _overlap_ratio(candidate.box, existing.box) < 0.5:
                continue
            if candidate.pii_type in broad_types and _contains(
                candidate.box, existing.box
            ):
                # A label-backed full address subsumes its street and ZIP
                # fragments from the regex pass.
                drop.add(index)
            elif existing.pii_type in broad_types and _contains(
                existing.box, candidate.box
            ):
                keep = False
                break
            elif existing.confidence >= candidate.confidence:
                keep = False
                break
            else:
                drop.add(index)
        if not keep:
            continue
        if drop:
            merged = [
                existing
                for index, existing in enumerate(merged)
                if index not in drop
            ]
        merged.append(candidate)
    return sorted(
        merged,
        key=lambda item: (
            item.page,
            item.box[1] if item.box else 0.0,
            item.box[0] if item.box else 0.0,
        ),
    )


class LabelDetector:
    """PII candidates backed by form labels and adjacent values."""

    name = "labels"

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
        words: Sequence[Any] | None = None,
    ) -> list[PiiCandidate]:
        return detect_labeled_values(words, page=page, page_type=page_type)


class FormsDetector:
    """Regex plus form-label detection, de-duplicated.

    This is the recommended detector for forms: structured identifiers come
    from the regex pass, while names, addresses and other label-backed values
    come from the label pass.
    """

    name = "forms"

    def __init__(self) -> None:
        self._regex = RegexDetector()

    def detect(
        self,
        text: str,
        *,
        page: int,
        page_type: str | None = None,
        words: Sequence[Any] | None = None,
    ) -> list[PiiCandidate]:
        regex = self._regex.detect(
            text,
            page=page,
            page_type=page_type,
            words=words,
        )
        labeled = detect_labeled_values(words, page=page, page_type=page_type)
        return _merge_candidates(regex, labeled)


__all__ = ["FormsDetector", "LabelDetector", "detect_labeled_values"]
