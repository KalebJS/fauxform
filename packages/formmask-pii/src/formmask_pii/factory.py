"""Detector factory with lazy optional imports."""

from __future__ import annotations

from typing import Any

from formmask_pii.base import PiiDetector
from formmask_pii.errors import MissingDependency
from formmask_pii.forms import FormsDetector
from formmask_pii.regex import RegexDetector


def get_detector(kind: str = "regex", **options: Any) -> PiiDetector:
    if kind == "regex":
        return RegexDetector()
    if kind == "forms":
        return FormsDetector()
    if kind == "presidio":
        try:
            from formmask_pii.presidio import PresidioDetector

            return PresidioDetector(**options)
        except MissingDependency:
            raise
        except ImportError as exc:
            raise MissingDependency(
                "Presidio is not installed; install formmask-pii[presidio]"
            ) from exc
    raise ValueError(f"Unknown PII detector {kind!r}")
