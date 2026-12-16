"""ORB layout-similarity page recognition.

The fallback compares a normalized target page raster with the raw reference
page for every configured page type.  It runs only after rules and sequence
matching leave a page unresolved, so it is never used to second-guess an
explicit rule or a declared sequence.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fauxform_core.schemas import PageMatch, PageTemplate
from fauxform_registration import FeatureMatch, FeatureSet, match_features

_MIN_COVERAGE = 0.05


@dataclass
class LayoutTemplate:
    """Reference feature set for one page type."""

    page_type: str
    features: FeatureSet

    @classmethod
    def from_image(cls, page_type: str, image: np.ndarray) -> LayoutTemplate:
        return cls(page_type=page_type, features=FeatureSet.from_image(image))


@dataclass
class LayoutRecognizer:
    """Score a target page image against every reference page type.

    ``expected_templates`` records how many page types were configured before
    unusable reference pages were dropped.  Relative confidence assumes every
    competitor was scored, so a missing reference page scales the result down
    (a single remaining template scores 0.0 instead of 1.0).
    """

    templates: list[LayoutTemplate]
    min_inliers: int = 12
    min_coverage: float = _MIN_COVERAGE
    expected_templates: int = 0

    @classmethod
    def from_images(
        cls,
        templates: list[PageTemplate],
        images: dict[str, np.ndarray],
    ) -> LayoutRecognizer:
        layout_templates = []
        for template in templates:
            image = images.get(template.page_type)
            if image is None:
                continue
            layout_templates.append(LayoutTemplate.from_image(template.page_type, image))
        return cls(
            templates=layout_templates,
            expected_templates=len(templates),
        )

    def score(self, image: np.ndarray) -> list[dict]:
        """Return ranked layout candidates for one normalized target image."""
        target = FeatureSet.from_image(image)
        scored: list[tuple[LayoutTemplate, FeatureMatch]] = []
        for template in self.templates:
            match = match_features(template.features, target)
            scored.append((template, match))

        scored.sort(key=lambda item: item[1].coverage, reverse=True)
        top_coverage = scored[0][1].coverage if scored else 0.0
        second_coverage = scored[1][1].coverage if len(scored) > 1 else 0.0
        available = len(scored)
        expected = max(available, self.expected_templates)
        candidates: list[dict] = []
        for index, (template, match) in enumerate(scored):
            if index == 0:
                confidence = _confidence(match, second_coverage)
            elif top_coverage > 0:
                # Lower-ranked candidates still carry a share, but never the
                # full confidence reserved for the leader.
                confidence = match.coverage / (top_coverage + match.coverage)
            else:
                confidence = 0.0
            if (
                match.method != "similarity"
                or match.inlier_count < self.min_inliers
                or match.coverage < self.min_coverage
            ):
                confidence = 0.0
            if expected > available > 0:
                # Missing reference pages remove competitors, so relative
                # confidence overstates certainty.  With one usable template
                # the page cannot be discriminated at all.
                confidence *= (available - 1) / (expected - 1)
            candidates.append(
                {
                    "page_type": template.page_type,
                    "confidence": round(confidence, 4),
                    "method": "layout",
                    "inlier_count": match.inlier_count,
                    "inlier_ratio": round(match.inlier_ratio, 4),
                    "coverage": round(match.coverage, 4),
                    "reference_keypoints": match.reference_keypoints,
                    "target_keypoints": match.target_keypoints,
                    "good_matches": match.good_matches,
                    "warning": match.warning,
                }
            )
        return candidates

    def recognize(self, page: int, text: str) -> PageMatch:
        """Compatibility shim: layout needs an image, which this protocol lacks."""
        return PageMatch(
            page=page,
            page_type=None,
            confidence=0.0,
            method="layout",
            warnings=["layout recognition requires a rendered target image"],
        )


def _confidence(match: FeatureMatch, next_coverage: float) -> float:
    coverage = match.coverage
    if coverage <= 0:
        return 0.0
    if next_coverage <= 0:
        return 1.0
    return coverage / (coverage + next_coverage)


def best_layout_match(
    candidates: list[dict],
    min_confidence: float,
    page: int = 0,
) -> PageMatch:
    """Turn ranked layout candidates into a page match."""
    if not candidates:
        return PageMatch(
            page=page,
            page_type=None,
            confidence=0.0,
            method="layout",
            warnings=["no layout templates configured"],
        )

    best = candidates[0]
    warnings = []
    if best["confidence"] < min_confidence:
        warnings.append(
            f"best layout confidence {best['confidence']:.2f} "
            f"is below {min_confidence:.2f}"
        )
    return PageMatch(
        page=page,
        page_type=str(best["page_type"]) if best["confidence"] >= min_confidence else None,
        confidence=float(best["confidence"]),
        method="layout",
        candidates=candidates,
        warnings=warnings,
    )
