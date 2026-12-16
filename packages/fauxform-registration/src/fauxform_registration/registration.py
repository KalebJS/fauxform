"""Reference → target page registration via ORB + partial affine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pymupdf

from fauxform_core.render import page_to_numpy

_ORB_FEATURES = 4000
_MIN_GOOD_MATCHES = 12
_MIN_INLIER_RATIO = 0.25
_RANSAC_REPROJ_THRESHOLD = 3.0


@dataclass
class FeatureSet:
    """ORB keypoints and descriptors for one rendered page."""

    keypoints: list[cv2.KeyPoint]
    descriptors: np.ndarray | None
    width: int
    height: int

    @property
    def keypoint_count(self) -> int:
        return len(self.keypoints)

    @classmethod
    def from_image(cls, image: np.ndarray) -> FeatureSet:
        gray = _to_gray(image)
        orb = cv2.ORB_create(nfeatures=_ORB_FEATURES)
        keypoints, descriptors = orb.detectAndCompute(gray, None)
        height, width = gray.shape[:2]
        return cls(
            keypoints=list(keypoints),
            descriptors=descriptors,
            width=int(width),
            height=int(height),
        )


@dataclass
class FeatureMatch:
    """ORB match quality between two feature sets.

    ``inlier_ratio`` is inliers / surviving good matches.  ``coverage`` is
    inliers / reference keypoints, which is what layout-similarity recognition
    uses: pages in the same family share chrome and footers, so the ratio alone
    stays high even for the wrong page type.
    """

    matrix: np.ndarray | None
    inlier_count: int
    inlier_ratio: float
    good_matches: int
    reference_keypoints: int
    target_keypoints: int
    scale: float
    angle_deg: float
    method: str
    warning: str | None = None

    @property
    def coverage(self) -> float:
        if self.reference_keypoints <= 0:
            return 0.0
        return self.inlier_count / self.reference_keypoints


@dataclass
class Registration:
    matrix: np.ndarray | None
    inlier_ratio: float
    inliers: int
    scale: float
    angle_deg: float
    method: str
    warning: str | None = None
    reference_keypoints: int = 0
    target_keypoints: int = 0
    good_matches: int = 0

    def apply(self, x: float, y: float) -> tuple[float, float]:
        if self.matrix is None:
            return float(x), float(y)
        pt = np.array([[x, y, 1.0]], dtype=np.float64).T
        tx, ty = self.matrix @ pt
        return float(tx[0]), float(ty[0])

    def unapply(self, x: float, y: float) -> tuple[float, float]:
        """Map normalized target pixels back to reference pixels."""
        if self.matrix is None:
            return float(x), float(y)
        inverse = cv2.invertAffineTransform(self.matrix)
        pt = np.array([[x, y, 1.0]], dtype=np.float64).T
        tx, ty = inverse @ pt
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


def _empty_match(
    ref: FeatureSet,
    tgt: FeatureSet,
    warning: str,
    *,
    method: str = "identity-fallback",
    inlier_count: int = 0,
    inlier_ratio: float = 0.0,
    good_matches: int = 0,
    scale: float = 1.0,
    angle_deg: float = 0.0,
) -> FeatureMatch:
    return FeatureMatch(
        matrix=None,
        inlier_count=inlier_count,
        inlier_ratio=inlier_ratio,
        good_matches=good_matches,
        reference_keypoints=ref.keypoint_count,
        target_keypoints=tgt.keypoint_count,
        scale=scale,
        angle_deg=angle_deg,
        method=method,
        warning=warning,
    )


def match_features(ref: FeatureSet, tgt: FeatureSet) -> FeatureMatch:
    """Match two ORB feature sets and estimate a 4-DOF similarity."""
    if (
        ref.descriptors is None
        or tgt.descriptors is None
        or ref.keypoint_count < _MIN_GOOD_MATCHES
        or tgt.keypoint_count < _MIN_GOOD_MATCHES
    ):
        return _empty_match(
            ref,
            tgt,
            "not enough ORB keypoints; using identity registration",
        )

    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    raw = bf.knnMatch(ref.descriptors, tgt.descriptors, k=2)
    good = []
    for pair in raw:
        if len(pair) < 2:
            continue
        match, nearest = pair
        if match.distance < 0.75 * nearest.distance:
            good.append(match)

    if len(good) < _MIN_GOOD_MATCHES:
        return _empty_match(
            ref,
            tgt,
            "not enough good ORB matches; using identity registration",
            good_matches=len(good),
        )

    src_pts = np.float32([ref.keypoints[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst_pts = np.float32([tgt.keypoints[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)

    matrix, inliers = cv2.estimateAffinePartial2D(
        src_pts,
        dst_pts,
        method=cv2.RANSAC,
        ransacReprojThreshold=_RANSAC_REPROJ_THRESHOLD,
    )

    if matrix is None:
        return _empty_match(
            ref,
            tgt,
            "affine estimation failed; using identity registration",
            good_matches=len(good),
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

    if inlier_count < _MIN_GOOD_MATCHES or ratio < _MIN_INLIER_RATIO:
        return _empty_match(
            ref,
            tgt,
            f"registration quality too low ({ratio:.2f}); using identity registration",
            inlier_count=inlier_count,
            inlier_ratio=ratio,
            good_matches=len(good),
            scale=scale,
            angle_deg=angle_deg,
        )

    return FeatureMatch(
        matrix=matrix,
        inlier_count=inlier_count,
        inlier_ratio=ratio,
        good_matches=len(good),
        reference_keypoints=ref.keypoint_count,
        target_keypoints=tgt.keypoint_count,
        scale=scale,
        angle_deg=angle_deg,
        method="similarity",
    )


def _registration_from_match(match: FeatureMatch) -> Registration:
    return Registration(
        matrix=match.matrix,
        inlier_ratio=match.inlier_ratio,
        inliers=match.inlier_count,
        scale=match.scale,
        angle_deg=match.angle_deg,
        method=match.method,
        warning=match.warning,
        reference_keypoints=match.reference_keypoints,
        target_keypoints=match.target_keypoints,
        good_matches=match.good_matches,
    )


def register_reference_to_target(
    ref_page: pymupdf.Page | None,
    tgt_page: pymupdf.Page | None,
    dpi: int,
    ref_image: np.ndarray | None = None,
    tgt_image: np.ndarray | None = None,
) -> Registration:
    """Compute 4-DOF similarity between reference and target pages.

    The matrix maps **reference pixels** to **normalized target pixels** at
    ``dpi``.  Callers that preprocess the target (orientation, crop, deskew)
    should pass the normalized ``tgt_image`` so the matrix stays in that frame.
    """
    if ref_image is None:
        if ref_page is None:
            raise ValueError("reference page or image is required")
        ref_image = page_to_numpy(ref_page, dpi=dpi)
    if tgt_image is None:
        if tgt_page is None:
            raise ValueError("target page or image is required")
        tgt_image = page_to_numpy(tgt_page, dpi=dpi)

    ref_set = FeatureSet.from_image(ref_image)
    tgt_set = FeatureSet.from_image(tgt_image)
    return _registration_from_match(match_features(ref_set, tgt_set))
