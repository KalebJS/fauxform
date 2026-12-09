"""Page recognition scaffolding."""

from __future__ import annotations

from formmask_pages.base import PageRecognizer
from formmask_pages.layout import LayoutRecognizer
from formmask_pages.order import OrderedRecognizer
from formmask_pages.recognizer import recognize_page
from formmask_pages.rules import RuleRecognizer

__all__ = [
    "LayoutRecognizer",
    "OrderedRecognizer",
    "PageRecognizer",
    "RuleRecognizer",
    "recognize_page",
]
