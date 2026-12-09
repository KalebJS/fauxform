"""Residual skew estimation."""

from __future__ import annotations

import numpy as np


def estimate_skew(image: np.ndarray) -> float:
    """Return the residual page skew in degrees.

    Image-only pages will be straightened before masking. Text pages continue
    to rely on registration-based box mapping so they are not rasterized.
    """
    raise NotImplementedError("skew estimation is planned for the preprocessing phase")
