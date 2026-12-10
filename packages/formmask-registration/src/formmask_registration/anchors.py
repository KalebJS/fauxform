"""Anchor patch search on a target page."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pymupdf

from formmask_core.config import AnchorConfig
from formmask_core.render import page_to_numpy, pt_to_px, px_to_pt
from formmask_registration.registration import Registration


def load_anchor_patch(config_dir: Path, anchor: AnchorConfig) -> np.ndarray | None:
    path = config_dir / anchor.patch
    if not path.exists():
        return None
    arr = cv2.imread(str(path))
    if arr is None:
        return None
    return cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)


def _anchor_nominal_rect(
    anchor: AnchorConfig, field_box: list[float], dpi: int
) -> tuple[float, float, float, float]:
    """Return nominal anchor patch (x0,y0,x1,y1) in reference pixels."""
    if anchor.search is not None:
        # Interpret search as [x, y, w, h] in reference points.
        sx, sy, sw, sh = anchor.search
        x0 = pt_to_px(sx, dpi)
        y0 = pt_to_px(sy, dpi)
        x1 = pt_to_px(sx + sw, dpi)
        y1 = pt_to_px(sy + sh, dpi)
    else:
        x0 = pt_to_px(field_box[0], dpi)
        y0 = pt_to_px(field_box[1], dpi)
        x1 = pt_to_px(field_box[2], dpi)
        y1 = pt_to_px(field_box[3], dpi)
    return x0, y0, x1, y1


def search_anchor(
    tgt_page: pymupdf.Page,
    anchor: AnchorConfig,
    field_box: list[float],
    dpi: int,
    registration: Registration,
    config_dir: Path,
    search_radius: int = 60,
    min_anchor_score: float = 0.72,
    tgt_image: np.ndarray | None = None,
) -> tuple[list[float] | None, float, str | None]:
    """Return (normalized target box in points, score, warning)."""
    patch = load_anchor_patch(config_dir, anchor)
    if patch is None:
        return None, 0.0, f"anchor patch {anchor.patch!r} not found"

    patch_gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    if patch_gray.std() < 4.0:
        return None, 0.0, f"anchor patch {anchor.patch!r} is degenerate (flat)"

    ax0, ay0, ax1, ay1 = _anchor_nominal_rect(anchor, field_box, dpi)
    pw = ax1 - ax0
    ph = ay1 - ay0
    cx_ref = (ax0 + ax1) / 2
    cy_ref = (ay0 + ay1) / 2

    cx_map, cy_map = registration.apply(cx_ref, cy_ref)

    tgt_img = tgt_image if tgt_image is not None else page_to_numpy(tgt_page, dpi=dpi)
    tgt_gray = cv2.cvtColor(tgt_img, cv2.COLOR_RGB2GRAY)
    H, W = tgt_gray.shape

    x0 = int(max(0, cx_map - search_radius - pw / 2))
    y0 = int(max(0, cy_map - search_radius - ph / 2))
    x1 = int(min(W, cx_map + search_radius + pw / 2))
    y1 = int(min(H, cy_map + search_radius + ph / 2))
    if x1 - x0 < pw or y1 - y0 < ph:
        return None, 0.0, "search window too small for anchor patch"

    window = tgt_gray[y0:y1, x0:x1]
    if window.std() < 4.0:
        return None, 0.0, "search window is degenerate (flat)"

    result = cv2.matchTemplate(window, patch_gray, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)
    dx, dy = max_loc
    actual_cx = x0 + dx + pw / 2
    actual_cy = y0 + dy + ph / 2
    correction_x = actual_cx - cx_map
    correction_y = actual_cy - cy_map

    # Map field box corners through registration, then apply correction.
    ref_corners = [
        (pt_to_px(field_box[0], dpi), pt_to_px(field_box[1], dpi)),
        (pt_to_px(field_box[2], dpi), pt_to_px(field_box[1], dpi)),
        (pt_to_px(field_box[2], dpi), pt_to_px(field_box[3], dpi)),
        (pt_to_px(field_box[0], dpi), pt_to_px(field_box[3], dpi)),
    ]
    tgt_corners = []
    for rx, ry in ref_corners:
        tx, ty = registration.apply(rx, ry)
        tgt_corners.append((tx + correction_x, ty + correction_y))

    xs = [c[0] for c in tgt_corners]
    ys = [c[1] for c in tgt_corners]
    box_target_px = [min(xs), min(ys), max(xs), max(ys)]
    box_target_pt = [px_to_pt(v, dpi) for v in box_target_px]

    if max_val < min_anchor_score:
        # A low-confidence match must not be used as if it were located.  Return
        # no box so callers mark the field anchor-missing and verification fails
        # instead of silently masking the wrong region.
        return None, max_val, f"anchor score {max_val:.2f} below threshold"

    return box_target_pt, max_val, None
