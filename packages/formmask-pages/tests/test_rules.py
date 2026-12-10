"""Rule and sequence page recognition."""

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


def test_rule_recognizer_scores_every_rule_for_a_page_type() -> None:
    templates = [PageTemplate("alpha", 1), PageTemplate("beta", 2)]
    rules = [
        RecognitionRule(page_type="beta", text_any=["Beta marker"]),
        RecognitionRule(page_type="beta", text_any=["Second marker", "Another"]),
    ]
    recognizer = RuleRecognizer(templates, rules)

    # Only the second beta rule matches; the first used to hide it.
    second = recognizer.recognize(1, "Second marker")
    assert second.page_type == "beta"
    assert second.confidence == 0.5

    # Both rules match; the page type keeps the best score.
    both = recognizer.recognize(2, "Beta marker\nSecond marker")
    assert both.page_type == "beta"
    assert both.confidence == 1.0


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


def test_recognize_page_rejects_below_threshold_rule_matches() -> None:
    match = recognize_page(
        page=1,
        text="Account summary",
        templates=_templates(),
        recognition=RecognitionConfig(
            rules=[
                RecognitionRule(
                    page_type="summary",
                    text_any=["Account summary", "Statement period"],
                )
            ],
        ),
    )

    assert match.page_type is None
    assert match.method == "unmatched"
    assert any("below" in warning for warning in match.warnings)


def test_unknown_sequence_type_does_not_block_single_template_fallback() -> None:
    match = recognize_page(
        page=1,
        text="anything",
        templates=[PageTemplate("page_1", 1)],
        recognition=RecognitionConfig(sequence=[SequenceEntry("missing")]),
    )

    assert match.page_type == "page_1"
    assert match.method == "single-template"


def test_ordered_recognizer_leaves_unknown_sequence_types_unresolved() -> None:
    recognizer = OrderedRecognizer(
        templates=_templates(),
        sequence=[SequenceEntry("missing")],
    )

    match = recognizer.recognize(1, "")

    assert match.page_type is None
    assert match.confidence == 0.0
    assert any("no reference page" in warning for warning in match.warnings)
