"""Small deterministic image geometry helpers shared by preprocess steps."""

from __future__ import annotations

import cv2
import numpy as np

_ROTATE_CODES = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def rotate_quarter(image: np.ndarray, rotation_deg: int) -> np.ndarray:
    """Rotate an image by a clockwise quarter-turn."""
    rotation = int(rotation_deg) % 360
    if rotation == 0:
        return image
    code = _ROTATE_CODES.get(rotation)
    if code is None:
        raise ValueError(f"rotation must be 0/90/180/270, got {rotation_deg!r}")
    return cv2.rotate(image, code)


def rotate_about_center(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate about the image centre, replicating the paper edge.

    Positive angles follow OpenCV's convention (counter-clockwise on screen),
    matching ``registration.angle_deg`` and the masking deskew path.
    """
    if abs(angle_deg) < 1e-9:
        return image
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), angle_deg, 1.0)
    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
