"""Map PII text spans to OCR word boxes."""

from __future__ import annotations

from dataclasses import dataclass

from formmask_pii import text_span_box


@dataclass
class Word:
    text: str
    box: list[float]


def test_span_box_unions_multi_word_matches() -> None:
    words = [
        ("Email", [10, 10, 50, 22]),
        ("1234", [80, 30, 110, 42]),
        ("5678", [118, 30, 148, 42]),
        ("9012", [156, 30, 186, 42]),
    ]
    assert text_span_box(words, "1234 5678 9012") == [80, 30, 186, 42]


def test_span_box_ignores_whitespace_and_trailing_punctuation() -> None:
    words = [Word("alice@example.com,", [20, 40, 140, 52])]
    assert text_span_box(words, " alice@example.com ") == [20, 40, 140, 52]


def test_span_box_matches_across_line_wraps_and_case() -> None:
    words = [Word("Alice", [10, 10, 40, 22]), Word("Smith", [50, 24, 90, 36])]
    assert text_span_box(words, "alice smith") == [10, 10, 90, 36]


def test_span_box_returns_empty_when_no_word_matches() -> None:
    words = [("Alice", [10, 10, 40, 22])]
    assert text_span_box(words, "bob@example.com") == []
    assert text_span_box([], "anything") == []


def test_span_box_selects_duplicate_occurrences() -> None:
    words = [
        ("Account", [10, 10, 60, 22]),
        ("1234", [70, 10, 100, 22]),
        ("5678", [105, 10, 135, 22]),
        ("9012", [140, 10, 170, 22]),
        ("Backup", [10, 40, 60, 52]),
        ("1234", [70, 40, 100, 52]),
        ("5678", [105, 40, 135, 52]),
        ("9012", [140, 40, 170, 52]),
    ]

    assert text_span_box(words, "1234 5678 9012") == [70, 10, 170, 22]
    assert text_span_box(words, "1234 5678 9012", occurrence=1) == [70, 40, 170, 52]
    assert text_span_box(words, "1234 5678 9012", occurrence=2) == []


def test_span_box_counts_mixed_case_duplicates_once_each() -> None:
    words = [("Alice@Example.com", [10, 10, 130, 22]), ("alice@example.com", [150, 10, 270, 22])]

    assert text_span_box(words, "ALICE@example.COM") == [10, 10, 130, 22]
    assert text_span_box(words, "ALICE@example.COM", occurrence=1) == [150, 10, 270, 22]
