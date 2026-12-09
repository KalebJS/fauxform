"""Quarter-turn page orientation detection."""

from __future__ import annotations

import pymupdf


def detect_orientation(page: pymupdf.Page) -> int:
    """Return the clockwise rotation needed to make text upright.

    Implementation lands with the preprocessing phase. The return value will be
    one of 0/90/180/270 and feeds ``PageTransform.rotation_deg``.
    """
    raise NotImplementedError("orientation detection is planned for the preprocessing phase")
