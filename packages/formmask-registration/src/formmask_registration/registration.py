"""Reference → target page registration via ORB + partial affine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pymupdf

from formmask_core.render import page_to_numpy


@dataclass
class Registration:
    matrix: np.ndarray | None
    inlier_ratio: float
    inliers: int
    scale: float
    angle_deg: float
    method: str
    warning: str | None = None

    def apply(self, x: float, y: float) -> tuple[float, float]:
        if self.matrix is None:
            return float(x), float(y)
        pt = np.array([[x, y, 1.0]], dtype=np.float64).T
        tx, ty = self.matrix @ pt
        return float(tx[0]), float(ty[0])

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe registration summary.

        ``inliers`` historically meant the inlier ratio in manifests; keep that
        key for compatibility and expose the raw count as ``inlier_count``.
        """
        return {
            "inliers": self.inlier_ratio,
            "inlier_count": self.inliers,
            "inlier_ratio": self.inlier_ratio,
            "scale": self.scale,
            "angle_deg": self.angle_deg,
            "method": self.method,
            "warning": self.warning,
        }


def _to_gray(img: np.ndarray) -> np.ndarray:
    if len(img.shape) == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def register_reference_to_target(
    ref_page: pymupdf.Page,
    tgt_page: pymupdf.Page,
    dpi: int,
    ref_image: np.ndarray | None = None,
    tgt_image: np.ndarray | None = None,
) -> Registration:
    """Compute 4-DOF similarity between reference and target pages.

    The matrix maps **reference pixels** to **normalized target pixels** at
    ``dpi``.  Callers that preprocess the target (orientation, crop, deskew)
    should pass the normalized ``tgt_image`` so the matrix stays in that frame.
    """
    ref_img = ref_image if ref_image is not None else page_to_numpy(ref_page, dpi=dpi)
    tgt_img = tgt_image if tgt_image is not None else page_to_numpy(tgt_page, dpi=dpi)
    ref_gray = _to_gray(ref_img)
    tgt_gray = _to_gray(tgt_img)

    orb = cv2.ORB_create(nfeatures=4000)
    kp1, des1 = orb.detectAndCompute(ref_gray, None)
    kp2, des2 = orb.detectAndCompute(tgt_gray, None)

    if des1 is None or des2 is None or len(kp1) < 12 or len(kp2) < 12:
        return Registration(
            matrix=None,
            inlier_ratio=0.0,
            inliers=0,
            scale=1.0,
            angle_deg=0.0,
            method="identity-fallback",
            warning="not enough ORB keypoints; using identity registration",
        )

    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    raw = bf.knnMatch(des1, des2, k=2)
    good = []
    for pair in raw:
        if len(pair) < 2:
            continue
        m, n = pair
        if m.distance < 0.75 * n.distance:
            good.append(m)

    if len(good) < 12:
        return Registration(
            matrix=None,
            inlier_ratio=0.0,
            inliers=0,
            scale=1.0,
            angle_deg=0.0,
            method="identity-fallback",
            warning="not enough good ORB matches; using identity registration",
        )

    src_pts = np.float32([kp1[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst_pts = np.float32([kp2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)

    matrix, inliers = cv2.estimateAffinePartial2D(src_pts, dst_pts, method=cv2.RANSAC, ransacReprojThreshold=3.0)

    if matrix is None:
        return Registration(
            matrix=None,
            inlier_ratio=0.0,
            inliers=0,
            scale=1.0,
            angle_deg=0.0,
            method="identity-fallback",
            warning="affine estimation failed; using identity registration",
        )

    inlier_count = int(np.sum(inliers)) if inliers is not None else 0
    ratio = inlier_count / len(good)

    # 4-DOF similarity matrix:
    # [ scale*cos(theta)  -scale*sin(theta)  tx ]
    # [ scale*sin(theta)   scale*cos(theta)  ty ]
    a, c = matrix[0, 0], matrix[1, 0]
    scale = math.hypot(a, c)
    angle = math.atan2(c, a)
    angle_deg = math.degrees(angle)

    if inlier_count < 12 or ratio < 0.25:
        return Registration(
            matrix=None,
            inlier_ratio=ratio,
            inliers=inlier_count,
            scale=scale,
            angle_deg=angle_deg,
            method="identity-fallback",
            warning=f"registration quality too low ({ratio:.2f}); using identity registration",
        )

    return Registration(
        matrix=matrix,
        inlier_ratio=ratio,
        inliers=inlier_count,
        scale=scale,
        angle_deg=angle_deg,
        method="similarity",
    )
