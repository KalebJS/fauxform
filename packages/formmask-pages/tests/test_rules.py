"""Scaffold tests: rule and sequence page recognition."""

from __future__ import annotations

from formmask_core.config import RecognitionConfig, RecognitionRule, SequenceEntry
from formmask_core.schemas import PageTemplate
from formmask_pages import OrderedRecognizer, RuleRecognizer, recognize_page


def _templates() -> list[PageTemplate]:
    return [PageTemplate("summary", 1), PageTemplate("transactions", 2)]


def _rules() -> list[RecognitionRule]:
    return [
        RecognitionRule(
            page_type="summary",
            text_any=["Account summary"],
            text_none=["Transactions"],
        ),
        RecognitionRule(
            page_type="transactions",
            text_any=["Transactions", "Beginning balance"],
        ),
    ]


def test_rule_recognizer_uses_positive_and_negative_phrases() -> None:
    recognizer = RuleRecognizer(_templates(), _rules())

    summary = recognizer.recognize(1, "Account summary\nStatement period")
    assert summary.page_type == "summary"
    assert summary.confidence == 1.0

    transactions = recognizer.recognize(
        2, "Transactions\nBeginning balance 100.00"
    )
    assert transactions.page_type == "transactions"
    assert transactions.confidence == 1.0

    # text_none disqualifies summary even when its positive phrase appears.
    both = recognizer.recognize(3, "Account summary\nTransactions")
    assert both.page_type == "transactions"


def test_ordered_recognizer_repeats_the_last_entry() -> None:
    recognizer = OrderedRecognizer(
        templates=_templates(),
        sequence=[
            SequenceEntry("summary"),
            SequenceEntry("transactions", repeat=True),
        ],
    )

    assert recognizer.recognize(1, "").page_type == "summary"
    assert recognizer.recognize(2, "").page_type == "transactions"
    assert recognizer.recognize(5, "").page_type == "transactions"


def test_recognize_page_falls_back_to_single_template() -> None:
    match = recognize_page(
        page=1,
        text="anything",
        templates=[PageTemplate("page_1", 1)],
        recognition=RecognitionConfig(),
    )
    assert match.page_type == "page_1"
    assert match.method == "single-template"
