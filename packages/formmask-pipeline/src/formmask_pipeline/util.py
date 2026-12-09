"""Small shared helpers that do not belong to a single stage."""

from __future__ import annotations

from typing import Iterable


def dedupe(items: Iterable[str]) -> list[str]:
    """Drop empty and repeated strings, preserving first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


__all__ = ["dedupe"]
