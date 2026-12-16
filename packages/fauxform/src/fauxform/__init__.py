"""Umbrella package for fauxform.

The pipeline lives in focused workspace packages (``fauxform_core``,
``fauxform_registration``, ``fauxform_masking``, ``fauxform_pipeline``,
``fauxform_api`` and ``fauxform_cli``). This package exists so the historical
``python -m fauxform`` entry point keeps working.
"""

from __future__ import annotations

from fauxform_cli import main
from fauxform_core import __version__

__all__ = ["__version__", "main"]
