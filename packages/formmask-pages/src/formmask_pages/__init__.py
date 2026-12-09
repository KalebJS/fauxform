"""Page templates, rules, sequence alignment and layout recognition."""

from __future__ import annotations

from formmask_pages.base import PageRecognizer
from formmask_pages.layout import LayoutRecognizer, LayoutTemplate
from formmask_pages.order import OrderedRecognizer, SequenceAlignment, align_sequence
from formmask_pages.recognizer import (
    PageObservation,
    RecognitionOutcome,
    recognize_document,
    recognize_page,
)
from formmask_pages.rules import RuleRecognizer

__all__ = [
    "LayoutRecognizer",
    "LayoutTemplate",
    "OrderedRecognizer",
    "PageObservation",
    "PageRecognizer",
    "RecognitionOutcome",
    "RuleRecognizer",
    "SequenceAlignment",
    "align_sequence",
    "recognize_document",
    "recognize_page",
]
