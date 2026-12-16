"""Reference-to-target page registration and anchor search."""

from __future__ import annotations

from fauxform_registration.anchors import load_anchor_patch, search_anchor
from fauxform_registration.registration import (
    FeatureMatch,
    FeatureSet,
    Registration,
    match_features,
    register_reference_to_target,
)

__all__ = [
    "FeatureMatch",
    "FeatureSet",
    "Registration",
    "load_anchor_patch",
    "match_features",
    "register_reference_to_target",
    "search_anchor",
]
