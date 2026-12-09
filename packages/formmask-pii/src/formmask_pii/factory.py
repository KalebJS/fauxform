"""Detector factory with lazy optional imports."""

from __future__ import annotations

from formmask_pii.base import PiiDetector
from formmask_pii.errors import MissingDependency
from formmask_pii.regex import RegexDetector


def get_detector(kind: str = "regex") -> PiiDetector:
    if kind == "regex":
        return RegexDetector()
    if kind == "presidio":
        try:
            from formmask_pii.presidio import PresidioDetector
        except ImportError as exc:
            raise MissingDependency(
                "Presidio is not installed; install formmask-pii[presidio]"
            ) from exc
        try:
            return PresidioDetector()
        except ImportError as exc:
            raise MissingDependency(
                "Presidio is not installed; install formmask-pii[presidio]"
            ) from exc
    raise ValueError(f"Unknown PII detector {kind!r}")
