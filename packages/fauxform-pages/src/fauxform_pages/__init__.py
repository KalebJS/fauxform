"""Page templates, rules, sequence alignment and layout recognition."""

from __future__ import annotations

from fauxform_pages.layout import LayoutRecognizer, LayoutTemplate
from fauxform_pages.order import OrderedRecognizer, SequenceAlignment, align_sequence
from fauxform_pages.recognizer import (
    PageObservation,
    RecognitionOutcome,
    recognize_document,
    recognize_page,
)
from fauxform_pages.rules import RuleRecognizer

__all__ = [
    "LayoutRecognizer",
    "LayoutTemplate",
    "OrderedRecognizer",
    "PageObservation",
    "RecognitionOutcome",
    "RuleRecognizer",
    "SequenceAlignment",
    "align_sequence",
    "recognize_document",
    "recognize_page",
]
