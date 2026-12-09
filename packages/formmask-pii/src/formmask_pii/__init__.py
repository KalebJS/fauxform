"""PII candidate detection, box mapping and acceptance workflow."""

from __future__ import annotations

from formmask_pii.base import PiiDetector
from formmask_pii.boxes import text_span_box
from formmask_pii.errors import MissingDependency
from formmask_pii.factory import get_detector
from formmask_pii.mapping import generator_for_pii_type
from formmask_pii.presidio import PresidioDetector
from formmask_pii.regex import RegexDetector
from formmask_pii.workflow import accept_candidates, candidate_to_field

__all__ = [
    "MissingDependency",
    "PiiDetector",
    "PresidioDetector",
    "RegexDetector",
    "accept_candidates",
    "candidate_to_field",
    "generator_for_pii_type",
    "get_detector",
    "text_span_box",
]
