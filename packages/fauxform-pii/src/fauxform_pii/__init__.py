"""PII candidate detection, box mapping and acceptance workflow."""

from __future__ import annotations

from fauxform_pii.base import PiiDetector
from fauxform_pii.boxes import text_span_box
from fauxform_pii.errors import MissingDependency
from fauxform_pii.factory import get_detector
from fauxform_pii.forms import FormsDetector, LabelDetector, detect_labeled_values
from fauxform_pii.mapping import KNOWN_PII_TYPES, generator_for_pii_type
from fauxform_pii.presidio import PresidioDetector
from fauxform_pii.regex import RegexDetector
from fauxform_pii.union import detect_union, merge_candidates
from fauxform_pii.workflow import accept_candidates, candidate_to_field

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
