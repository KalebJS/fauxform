"""Document-level recognition: sequence alignment, overrides and layout fallback."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from fauxform_core.config import RecognitionConfig, RecognitionRule, SequenceEntry
from fauxform_core.schemas import PageTemplate
from fauxform_pages import (
    LayoutRecognizer,
    PageObservation,
    recognize_document,
    recognize_page,
)


def _templates() -> list[PageTemplate]:
    return [
        PageTemplate("summary", 1),
        PageTemplate("transactions", 2),
        PageTemplate("signature", 4),
    ]


def _observations(count: int, text: str = "") -> list[PageObservation]:
    return [PageObservation(page=page, text=text) for page in range(1, count + 1)]


def _pattern(seed: int) -> np.ndarray:
    image = np.full((500, 400, 3), 255, np.uint8)
    for row in range(5):
        for column in range(4):
            x = 30 + column * 90
            y = 40 + row * 85
            kind = (row + column + seed) % 3
            if kind == 0:
                cv2.rectangle(image, (x, y), (x + 60, y + 45), (0, 0, 0), 2)
            elif kind == 1:
                cv2.circle(image, (x + 30, y + 22), 20, (0, 0, 255), 2)
            else:
                cv2.line(image, (x, y + 40), (x + 70, y), (0, 128, 0), 3)
            cv2.putText(
                image,
                f"{seed}{row}{column}",
                (x + 4, y + 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (0, 0, 0),
                1,
            )
    return image


def test_sequence_aligns_mid_sequence_repeat() -> None:
    recognition = RecognitionConfig(
        sequence=[
            SequenceEntry("summary"),
            SequenceEntry("transactions", repeat=True),
            SequenceEntry("signature"),
        ],
        layout_fallback=False,
    )
    outcome = recognize_document(_observations(4), _templates(), recognition)
    assert [outcome.matches[page].page_type for page in range(1, 5)] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]
    assert all(outcome.matches[page].method == "sequence" for page in range(1, 5))


def test_optional_sequence_entry_can_be_skipped() -> None:
    recognition = RecognitionConfig(
        sequence=[
            SequenceEntry("summary"),
            SequenceEntry("transactions", repeat=True),
            SequenceEntry("signature", optional=True),
        ],
        layout_fallback=False,
    )
    outcome = recognize_document(_observations(3), _templates(), recognition)
    assert [outcome.matches[page].page_type for page in range(1, 4)] == [
        "summary",
        "transactions",
        "transactions",
    ]
    assert any("optional" in warning for warning in outcome.warnings)


def test_confident_rule_overrides_conflicting_sequence_assignment() -> None:
    recognition = RecognitionConfig(
        rules=[RecognitionRule(page_type="summary", text_any=["Account summary"])],
        sequence=[SequenceEntry("summary"), SequenceEntry("transactions")],
        layout_fallback=False,
    )
    observations = [
        PageObservation(page=1, text="Account summary"),
        PageObservation(page=2, text="Account summary"),
    ]
    outcome = recognize_document(observations, _templates(), recognition)
    assert outcome.matches[2].page_type == "summary"
    assert outcome.matches[2].method == "rule"
    assert any("overrides sequence" in warning for warning in outcome.matches[2].warnings)


def test_page_map_override_still_consumes_its_sequence_slot() -> None:
    recognition = RecognitionConfig(
        page_map={1: "summary"},
        sequence=[
            SequenceEntry("summary"),
            SequenceEntry("transactions", repeat=True),
            SequenceEntry("signature"),
        ],
        layout_fallback=False,
    )
    outcome = recognize_document(_observations(4), _templates(), recognition)
    assert outcome.matches[1].method == "override"
    assert [outcome.matches[page].page_type for page in range(1, 5)] == [
        "summary",
        "transactions",
        "transactions",
        "signature",
    ]


def test_page_map_override_wins_over_rules() -> None:
    recognition = RecognitionConfig(
        page_map={2: "signature"},
        rules=[],
        sequence=[SequenceEntry("summary"), SequenceEntry("transactions")],
        layout_fallback=False,
    )
    outcome = recognize_document(_observations(2), _templates(), recognition)
    assert outcome.matches[2].page_type == "signature"
    assert outcome.matches[2].method == "override"


def test_below_threshold_rule_does_not_assign_a_page_type() -> None:
    recognition = RecognitionConfig(
        rules=[
            RecognitionRule(
                page_type="summary",
                text_any=["Account summary", "Statement period"],
            )
        ],
        layout_fallback=False,
    )

    outcome = recognize_document(
        [PageObservation(page=1, text="Account summary")],
        _templates(),
        recognition,
    )

    match = outcome.matches[1]
    assert match.page_type is None
    assert match.method == "unmatched"
    assert any("below" in warning for warning in match.warnings)
    assert match.candidates[0]["page_type"] == "summary"


def test_layout_confidence_is_zero_when_reference_pages_are_missing() -> None:
    reference_a = _pattern(1)
    recognizer = LayoutRecognizer.from_images(
        _templates()[:2],
        {"summary": reference_a},
    )

    candidates = recognizer.score(reference_a)

    assert candidates[0]["page_type"] == "summary"
    assert candidates[0]["confidence"] == 0.0


def test_sequence_alignment_handles_large_documents_iteratively() -> None:
    recognition = RecognitionConfig(
        sequence=[
            SequenceEntry("summary"),
            SequenceEntry("transactions", repeat=True),
        ],
        layout_fallback=False,
    )

    outcome = recognize_document(
        _observations(1500),
        _templates(),
        recognition,
    )

    assert len(outcome.matches) == 1500
    assert outcome.matches[1].page_type == "summary"
    assert outcome.matches[1500].page_type == "transactions"


def test_layout_recognizer_ranks_the_matching_page_type() -> None:
    reference_a = _pattern(1)
    reference_b = _pattern(2)
    target = reference_a.copy()
    matrix = np.float32([[1, 0, 8], [0, 1, 5]])
    target = cv2.warpAffine(
        target,
        matrix,
        (target.shape[1], target.shape[0]),
        borderValue=(255, 255, 255),
    )
    recognizer = LayoutRecognizer.from_images(
        _templates()[:2],
        {"summary": reference_a, "transactions": reference_b},
    )
    candidates = recognizer.score(target)
    assert candidates[0]["page_type"] == "summary"
    assert candidates[0]["confidence"] >= 0.6


def test_layout_fallback_only_runs_for_unresolved_pages() -> None:
    reference_a = _pattern(1)
    reference_b = _pattern(2)
    recognizer = LayoutRecognizer.from_images(
        _templates()[:2],
        {"summary": reference_a, "transactions": reference_b},
    )
    calls: list[int] = []

    def scorer(page: int) -> list[dict]:
        calls.append(page)
        return recognizer.score(reference_a)

    recognition = RecognitionConfig(
        rules=[RecognitionRule(page_type="summary", text_any=["Account summary"])],
        layout_fallback=True,
    )
    observations = [
        PageObservation(page=1, text="Account summary"),
        PageObservation(page=2, text=""),
    ]
    outcome = recognize_document(
        observations,
        _templates()[:2],
        recognition,
        layout_scorer=scorer,
    )
    assert calls == [2]
    assert outcome.matches[1].method == "rule"
    assert outcome.matches[2].method == "layout"


def test_sequence_assignment_without_templates_is_unmatched() -> None:
    outcome = recognize_document(
        _observations(1),
        [],
        RecognitionConfig(),
    )
    assert outcome.matches[1].page_type is None
    assert outcome.matches[1].method == "unmatched"


@pytest.mark.parametrize(
    ("mode", "engine"),
    [("auto", "native"), ("never", "tesseract")],
)
def test_config_accepts_supported_ocr_values(mode: str, engine: str) -> None:
    recognition = RecognitionConfig(ocr=mode, ocr_engine=engine)
    assert recognition.ocr == mode
    assert recognition.ocr_engine == engine


def test_bookmark_titles_route_pages_without_text_rules() -> None:
    observations = [
        PageObservation(page=1, text="", bookmark="Summary - account"),
        PageObservation(page=2, text="", bookmark="Transactions"),
        PageObservation(page=3, text="", bookmark="Signature"),
    ]
    outcome = recognize_document(
        observations,
        _templates(),
        RecognitionConfig(layout_fallback=False),
    )

    assert [outcome.matches[page].page_type for page in range(1, 4)] == [
        "summary",
        "transactions",
        "signature",
    ]
    assert [outcome.matches[page].method for page in range(1, 4)] == [
        "bookmark",
        "bookmark",
        "bookmark",
    ]


def test_page_labels_require_an_exact_match() -> None:
    templates = [PageTemplate("a", 1), PageTemplate("b", 2)]
    exact = recognize_document(
        [PageObservation(page=1, text="", label="A")],
        templates,
        RecognitionConfig(layout_fallback=False),
    )
    assert exact.matches[1].page_type == "a"
    assert exact.matches[1].method == "label"

    prefixed = recognize_document(
        [PageObservation(page=1, text="", label="A-1")],
        templates,
        RecognitionConfig(layout_fallback=False),
    )
    assert prefixed.matches[1].page_type is None


def test_confident_rule_wins_over_a_conflicting_bookmark() -> None:
    recognition = RecognitionConfig(
        rules=[RecognitionRule(page_type="summary", text_any=["Account summary"])],
        layout_fallback=False,
    )
    outcome = recognize_document(
        [PageObservation(page=1, text="Account summary", bookmark="Transactions")],
        _templates(),
        recognition,
    )

    assert outcome.matches[1].page_type == "summary"
    assert outcome.matches[1].method == "rule"


def test_bookmark_overrides_a_conflicting_sequence_assignment() -> None:
    recognition = RecognitionConfig(
        sequence=[SequenceEntry("summary"), SequenceEntry("transactions")],
        layout_fallback=False,
    )
    outcome = recognize_document(
        [
            PageObservation(page=1, text="", bookmark="Transactions"),
            PageObservation(page=2, text="", bookmark="Summary"),
        ],
        _templates(),
        recognition,
    )

    assert outcome.matches[1].page_type == "transactions"
    assert outcome.matches[1].method == "bookmark"
    assert any("overrides sequence" in warning for warning in outcome.matches[1].warnings)
    assert outcome.matches[2].page_type == "summary"


def _heading_templates() -> list[PageTemplate]:
    return [
        PageTemplate("summary", 1),
        PageTemplate("notes", 3),
        PageTemplate("signature", 4),
    ]


def test_heading_aliases_match_exact_and_continued_headers() -> None:
    recognition = RecognitionConfig(
        labels={"notes": ["Notes", "Additional information"]},
        layout_fallback=False,
    )

    exact = recognize_document(
        [
            PageObservation(
                page=1,
                text="",
                heading="FORM NP-1\nAdditional information\nPrepared by:",
            )
        ],
        _heading_templates(),
        recognition,
    )
    assert exact.matches[1].page_type == "notes"
    assert exact.matches[1].method == "heading"
    assert exact.matches[1].confidence == 0.85

    continued = recognize_document(
        [
            PageObservation(
                page=1,
                text="",
                heading="FORM NP-1\nNotes (continued)\nPrepared by:",
            )
        ],
        _heading_templates(),
        recognition,
    )
    assert continued.matches[1].page_type == "notes"
    assert continued.matches[1].method == "heading"
    assert continued.matches[1].confidence == 0.8


def test_heading_overrides_a_conflicting_sequence_assignment() -> None:
    recognition = RecognitionConfig(
        labels={"notes": ["Notes"]},
        sequence=[SequenceEntry("summary"), SequenceEntry("notes")],
        layout_fallback=False,
    )
    outcome = recognize_document(
        [
            PageObservation(page=1, text="", heading="Notes (continued)"),
            PageObservation(page=2, text="", heading="Notes"),
        ],
        _heading_templates(),
        recognition,
    )

    assert outcome.matches[1].page_type == "notes"
    assert outcome.matches[1].method == "heading"
    assert any(
        "overrides sequence assignment 'summary'" in warning
        for warning in outcome.matches[1].warnings
    )


def test_heading_does_not_scan_body_text() -> None:
    recognition = RecognitionConfig(
        labels={"notes": ["Notes"]},
        layout_fallback=False,
    )
    outcome = recognize_document(
        [PageObservation(page=1, text="Follow-up notes are attached", heading=None)],
        _heading_templates(),
        recognition,
    )

    assert outcome.matches[1].page_type is None
    assert outcome.matches[1].method == "unmatched"


def test_sequence_wins_when_no_heading_is_visible() -> None:
    recognition = RecognitionConfig(
        labels={"notes": ["Notes"]},
        sequence=[SequenceEntry("summary"), SequenceEntry("notes", repeat=True)],
        layout_fallback=False,
    )
    outcome = recognize_document(
        [PageObservation(page=page, text="") for page in range(1, 4)],
        [PageTemplate("summary", 1), PageTemplate("notes", 3)],
        recognition,
    )

    assert [outcome.matches[page].method for page in range(1, 4)] == [
        "sequence",
        "sequence",
        "sequence",
    ]


def test_bookmark_wins_over_a_conflicting_heading() -> None:
    recognition = RecognitionConfig(
        labels={"notes": ["Notes"]},
        layout_fallback=False,
    )
    outcome = recognize_document(
        [PageObservation(page=1, text="", heading="Notes", bookmark="Summary")],
        _heading_templates(),
        recognition,
    )

    assert outcome.matches[1].page_type == "summary"
    assert outcome.matches[1].method == "bookmark"


def test_confident_rule_wins_over_a_conflicting_heading() -> None:
    recognition = RecognitionConfig(
        rules=[RecognitionRule(page_type="summary", text_any=["Account summary"])],
        labels={"notes": ["Notes"]},
        layout_fallback=False,
    )
    outcome = recognize_document(
        [PageObservation(page=1, text="Account summary", heading="Notes")],
        _heading_templates(),
        recognition,
    )

    assert outcome.matches[1].page_type == "summary"
    assert outcome.matches[1].method == "rule"


def test_long_page_labels_allow_a_continuation_prefix() -> None:
    templates = [PageTemplate("summary", 1), PageTemplate("notes", 3)]
    outcome = recognize_document(
        [PageObservation(page=1, text="", label="notes continued")],
        templates,
        RecognitionConfig(layout_fallback=False),
    )

    assert outcome.matches[1].page_type == "notes"
    assert outcome.matches[1].method == "label"
    assert outcome.matches[1].confidence == 0.8


def test_recognize_page_matches_a_heading_without_document_context() -> None:
    match = recognize_page(
        1,
        "",
        _heading_templates(),
        RecognitionConfig(labels={"notes": ["Notes"]}, layout_fallback=False),
        heading="Notes (continued)",
    )

    assert match.page_type == "notes"
    assert match.method == "heading"
    assert match.confidence == 0.8
