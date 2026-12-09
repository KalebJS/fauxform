"""Optional-dependency errors shared by OCR adapters."""

from __future__ import annotations


class MissingDependency(RuntimeError):
    """Raised when an optional OCR extra is not installed."""
