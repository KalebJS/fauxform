"""Build a fresh template config.

Shared by ``fauxform init`` and the API/SPA "new project" flow so the
scaffold cannot drift between callers.  Every config is the unified
multi-page shape: ``reference.pages`` maps page types to reference pages and
a single-page form is simply one page type.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DEFAULT_DPI = 150
DEFAULT_SEARCH_RADIUS = 60
DEFAULT_MIN_ANCHOR_SCORE = 0.72


def build_config_scaffold(
    *,
    name: str,
    pdf: str,
    page: int = 1,
    dpi: int = DEFAULT_DPI,
    page_types: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Return the minimal valid config for a reference PDF.

    ``page_types`` maps page type names to reference page numbers.  When it is
    omitted, a single ``page_1`` type at ``page`` is created.
    """
    pages = dict(page_types) if page_types else {"page_1": page}
    return {
        "version": 2,
        "name": name,
        "reference": {
            "pdf": pdf,
            "dpi": dpi,
            "pages": pages,
        },
        "defaults": {
            "search_radius": DEFAULT_SEARCH_RADIUS,
            "min_anchor_score": DEFAULT_MIN_ANCHOR_SCORE,
        },
        "fields": [],
    }
