"""PII acceptance helpers shared by the CLI and API."""

from __future__ import annotations

from formmask_core.render import pt_to_px, px_to_pt
from formmask_pii.workflow import accept_candidates, candidate_to_field
from formmask_registration import Registration


def target_box_to_reference(
    box: list[float],
    registration: Registration,
    dpi: int,
) -> list[float]:
    """Map a normalized target-page box in points to reference points.

    The registration matrix maps reference pixels to normalized target pixels,
    so invert it corner-by-corner and reduce the result to axis-aligned bounds.
    """
    if len(box) != 4:
        return []
    if registration.matrix is None:
        return []
    x0, y0, x1, y1 = (float(value) for value in box)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    mapped = [
        registration.unapply(pt_to_px(x, dpi), pt_to_px(y, dpi)) for x, y in corners
    ]
    xs = [point[0] for point in mapped]
    ys = [point[1] for point in mapped]
    return [
        px_to_pt(min(xs), dpi),
        px_to_pt(min(ys), dpi),
        px_to_pt(max(xs), dpi),
        px_to_pt(max(ys), dpi),
    ]


__all__ = ["accept_candidates", "candidate_to_field", "target_box_to_reference"]
