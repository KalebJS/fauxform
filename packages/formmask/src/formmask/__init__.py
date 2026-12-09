"""Umbrella package for formmask.

The pipeline lives in focused workspace packages (``formmask_core``,
``formmask_registration``, ``formmask_masking``, ``formmask_pipeline``,
``formmask_api`` and ``formmask_cli``). This package exists so the historical
``python -m formmask`` entry point keeps working.
"""

from __future__ import annotations

from formmask_cli import main
from formmask_core import __version__

__all__ = ["__version__", "main"]
