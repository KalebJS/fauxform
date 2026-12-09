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
