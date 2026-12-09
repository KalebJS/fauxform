"""Optional Presidio detector behaviour with an injected analyzer."""

from __future__ import annotations

import importlib.util

import pytest

from formmask_pii import MissingDependency, PresidioDetector, get_detector


class FakeResult:
    def __init__(self, entity_type: str, start: int, end: int, score: float) -> None:
        self.entity_type = entity_type
        self.start = start
        self.end = end
        self.score = score


class FakeAnalyzer:
    def __init__(self, results: list[FakeResult]) -> None:
        self.results = results
        self.calls: list[dict] = []

    def analyze(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.results)


def test_presidio_maps_entities_and_boxes() -> None:
    text = "Email alice@example.com or 123-45-6789"
    analyzer = FakeAnalyzer(
        [
            FakeResult("EMAIL_ADDRESS", 6, 23, 0.95),
            FakeResult("US_SSN", 27, 38, 0.85),
        ]
    )
    detector = PresidioDetector(analyzer=analyzer, score_threshold=0.5)

    candidates = detector.detect(
        text,
        page=3,
        page_type="summary",
        words=[
            ("alice@example.com", [20, 10, 140, 22]),
            ("123-45-6789", [150, 10, 230, 22]),
        ],
    )

    assert [candidate.pii_type for candidate in candidates] == ["email", "ssn"]
    assert candidates[0].page == 3
    assert candidates[0].page_type == "summary"
    assert candidates[0].source == "presidio"
    assert candidates[0].box == [20, 10, 140, 22]
    assert candidates[1].box == [150, 10, 230, 22]
    assert analyzer.calls[0]["score_threshold"] == 0.5
    assert "EMAIL_ADDRESS" in analyzer.calls[0]["entities"]


def test_presidio_maps_duplicate_spans_to_distinct_boxes() -> None:
    text = "alice@example.com and alice@example.com"
    analyzer = FakeAnalyzer(
        [
            FakeResult("EMAIL_ADDRESS", 0, 17, 0.95),
            FakeResult("EMAIL_ADDRESS", 22, 39, 0.95),
        ]
    )
    words = [
        ("alice@example.com", [20, 10, 140, 22]),
        ("alice@example.com", [180, 10, 300, 22]),
    ]

    candidates = PresidioDetector(analyzer=analyzer).detect(text, page=1, words=words)

    assert [candidate.box for candidate in candidates] == [
        [20, 10, 140, 22],
        [180, 10, 300, 22],
    ]


def test_presidio_drops_overlapping_results() -> None:
    text = "alice@example.com"
    analyzer = FakeAnalyzer(
        [
            FakeResult("EMAIL_ADDRESS", 0, 17, 0.9),
            FakeResult("EMAIL_ADDRESS", 0, 5, 0.8),
        ]
    )
    candidates = PresidioDetector(analyzer=analyzer).detect(text, page=1)

    assert len(candidates) == 1
    assert candidates[0].text == text


def test_presidio_reports_missing_optional_dependency() -> None:
    if importlib.util.find_spec("presidio_analyzer") is not None:
        pytest.skip("Presidio is installed in this environment")
    with pytest.raises(MissingDependency, match="Presidio is not installed"):
        get_detector("presidio")
