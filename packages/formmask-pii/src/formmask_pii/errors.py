"""Dependency and detector errors."""

from __future__ import annotations


class MissingDependency(RuntimeError):
    """Raised when an optional PII extra is not installed."""
