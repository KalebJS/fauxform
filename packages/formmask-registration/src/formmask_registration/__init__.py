"""Reference-to-target page registration and anchor search."""

from __future__ import annotations

from formmask_registration.anchors import load_anchor_patch, search_anchor
from formmask_registration.registration import (
    Registration,
    register_reference_to_target,
)

__all__ = [
    "Registration",
    "load_anchor_patch",
    "register_reference_to_target",
    "search_anchor",
]
