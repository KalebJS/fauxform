"""PII candidate detection, box mapping and acceptance workflow."""

from __future__ import annotations

from formmask_pii.base import PiiDetector
from formmask_pii.boxes import text_span_box
from formmask_pii.errors import MissingDependency
from formmask_pii.factory import get_detector
from formmask_pii.forms import FormsDetector, LabelDetector, detect_labeled_values
from formmask_pii.mapping import KNOWN_PII_TYPES, generator_for_pii_type
from formmask_pii.presidio import PresidioDetector
from formmask_pii.regex import RegexDetector
from formmask_pii.union import detect_union, merge_candidates
from formmask_pii.workflow import accept_candidates, candidate_to_field

__all__ = [
    "FormsDetector",
    "KNOWN_PII_TYPES",
    "LabelDetector",
    "MissingDependency",
    "PiiDetector",
    "PresidioDetector",
    "RegexDetector",
    "accept_candidates",
    "candidate_to_field",
    "detect_labeled_values",
    "detect_union",
    "generator_for_pii_type",
    "get_detector",
    "merge_candidates",
    "text_span_box",
]
