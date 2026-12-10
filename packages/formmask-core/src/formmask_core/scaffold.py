"""Build a fresh v1 template config.

Shared by ``formmask init`` and the workbench/SPA "new project" flow so the
scaffold cannot drift between the CLI and the API.
"""

from __future__ import annotations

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
) -> dict[str, Any]:
    """Return the minimal valid v1 config for a reference PDF."""
    return {
        "version": 1,
        "name": name,
        "reference": {
            "pdf": pdf,
            "page": page,
            "dpi": dpi,
        },
        "defaults": {
            "search_radius": DEFAULT_SEARCH_RADIUS,
            "min_anchor_score": DEFAULT_MIN_ANCHOR_SCORE,
        },
        "fields": [],
    }
