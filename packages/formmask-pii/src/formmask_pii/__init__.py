"""PII candidate detection scaffolding."""

from __future__ import annotations

from formmask_pii.base import PiiDetector
from formmask_pii.errors import MissingDependency
from formmask_pii.factory import get_detector
from formmask_pii.mapping import generator_for_pii_type
from formmask_pii.regex import RegexDetector

__all__ = [
    "MissingDependency",
    "PiiDetector",
    "RegexDetector",
    "generator_for_pii_type",
    "get_detector",
]
