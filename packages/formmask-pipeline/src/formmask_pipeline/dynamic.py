"""Runtime parse plans: dynamic redaction, fallback and detected spans.

The parse policy is keyed by page type in the config.  A recognized page with
a policy gets either one runtime ``region`` field (``redact_all``) or one
``blank`` field per detected PII span (``redact_detected``).  An unrecognized
page is handled by the global fallback policy.  Nothing in this module writes
YAML.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING, Any

import numpy as np
import pymupdf

from formmask_core import Config, FieldConfig, ParsePolicy, StageError, pt_to_px
from formmask_core.schemas import PiiCandidate
from formmask_entities import infer_entities
from formmask_masking import ResolvedField, resolve_field_box
from formmask_masking.geometry import INK_DELTA, estimate_paper_gray
from formmask_pii import KNOWN_PII_TYPES, MissingDependency
from formmask_pipeline.observe import (
    ObservedPage,
    normalized_target_image,
    reobserve_with_policy,
)
from formmask_pipeline.pii import (
    detect_candidates_union,
    word_boxes,
    word_entries,
)
from formmask_pipeline.util import dedupe

if TYPE_CHECKING:  # pragma: no cover - typing only
    from formmask_pipeline.prepare import PreparedPage

FALLBACK_PAGE_TYPE = "_fallback"
"""Reserved page type for ephemeral fallback fields; never written to config."""

DEFAULT_MIN_OCR_CONFIDENCE = 0.75
"""Conservative median-confidence floor when the policy does not set one."""

_MIN_OVERLAP_AREA = 0.5
"""Ignore sub-point overlaps caused by rounding, not a real field collision."""


@dataclass
class ParsePlan:
    """Per-target-page decision produced by the parse policy."""

    page_type: str | None
    action: str
    redaction_style: str
    region_ref: list[float] | None
    region_target: list[float] | None = None
    fallback: bool = False
    escalated: bool = False
    escalation_reason: str | None = None
    detections: int = 0
    review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "dynamic",
            "action": self.action,
            "redaction_style": self.redaction_style,
            "fallback": self.fallback,
            "escalated": self.escalated,
            "escalation_reason": self.escalation_reason,
            "detections": self.detections,
            "review_required": self.review_required,
        }


@dataclass
class _OcrStats:
    """OCR coverage inside a detection region, used by the low-OCR check."""

    word_count: int
    median_confidence: float | None
    ink_fraction: float


@dataclass
class _DetectionEntry:
    """Detection output held until entity grouping and field construction."""

    prepared: PreparedPage
    plan: ParsePlan
    policy: ParsePolicy
    candidates: list[PiiCandidate]
    applied: bool


def plan_for_page(config: Config, prepared: PreparedPage) -> ParsePlan | None:
    """Return the parse plan for a recognized policy page or fallback page."""
    page_type = prepared.match.page_type
    if page_type is not None:
        policy = config.parse_policy(page_type)
        if policy is None:
            return None
        return ParsePlan(
            page_type=page_type,
            action=policy.action,
            redaction_style=policy.redaction_style,
            region_ref=list(policy.region) if policy.region is not None else None,
            review_required=policy.action != "redact_all",
        )

    fallback = config.parse_fallback
    if fallback.mode != "dynamic":
        return None
    return ParsePlan(
        page_type=None,
        action=fallback.action,
        redaction_style=fallback.redaction_style,
        region_ref=list(fallback.region) if fallback.region is not None else None,
        fallback=True,
        review_required=True,
    )


def apply_dynamic_parse(
    config: Config,
    prepared_pages: list[PreparedPage],
    *,
    target_doc: pymupdf.Document | None = None,
    reference_doc: pymupdf.Document | None = None,
) -> list[str]:
    """Attach runtime fields for every policy or fallback page.

    Must run after ``prepare_page`` (registration/static fields are final) and
    before ``mask_prepared_pages``.  ``target_doc`` and ``reference_doc`` are
    optional for callers that only need mapping validation; the document
    pipeline passes both so mapped regions can be checked against mapped
    static field boxes and dynamic pages can be re-OCR'd.

    ``redact_all`` appends one ``runtime_parse`` region field.  ``redact_detected``
    re-observes the page with the policy engine, runs the detector union and
    appends one ``runtime_pii`` blank field per span.  A low-OCR page escalates
    to ``redact_all`` by default instead of leaving handwriting unmasked.
    """
    warnings: list[str] = []
    validated: set[str] = set()
    detection_entries: list[_DetectionEntry] = []

    for prepared in prepared_pages:
        plan = prepared.parse
        if plan is None:
            continue
        if any(item.field.source in ("runtime_parse", "runtime_pii") for item in prepared.fields):
            continue

        if plan.action == "redact_all":
            warnings.extend(
                _apply_redact_all(
                    config,
                    prepared,
                    plan,
                    target_doc=target_doc,
                    reference_doc=reference_doc,
                    validated=validated,
                )
            )
            continue
        if plan.action != "redact_detected":
            raise StageError(
                f"page {prepared.page}: unsupported parse action {plan.action!r}"
            )
        if plan.fallback:
            raise StageError(
                f"page {prepared.page}: detection is not supported on dynamic "
                "fallback pages"
            )

        policy = config.parse_policy(prepared.match.page_type)
        if policy is None:
            continue
        target_page = _target_page(target_doc, prepared.page)
        if target_page is None:
            raise StageError(
                f"page {prepared.page}: parse action 'redact_detected' requires "
                "the target document page"
            )

        page_warnings: list[str] = []
        unknown_types = [
            pii_type
            for pii_type in policy.types or []
            if pii_type.casefold() not in KNOWN_PII_TYPES
        ]
        if unknown_types:
            page_warnings.append(
                f"page {prepared.page}: unknown PII type(s) "
                f"{', '.join(unknown_types)}; matching spans will be redacted "
                "rather than replaced"
            )
        region, region_warnings = detection_region(
            config,
            prepared,
            policy,
            target_page,
        )
        page_warnings.extend(region_warnings)
        observation, engine_problem = _observation_for_policy(
            config,
            prepared,
            policy,
            target_page,
            region,
        )
        stats = _region_stats(
            prepared,
            target_page,
            observation,
            region,
            config.reference_dpi,
        )
        low_ocr_reason = engine_problem or _low_ocr_reason(policy, stats)
        if low_ocr_reason is not None:
            page_warnings.append(
                f"page {prepared.page}: {low_ocr_reason}; "
                f"on_low_ocr={policy.on_low_ocr!r}"
            )
            plan.escalated = True
            plan.escalation_reason = low_ocr_reason
            plan.review_required = True
            if engine_problem is not None and policy.on_low_ocr != "redact_all":
                # A missing engine is a hard failure: never silently continue
                # with native text when the policy asked for real OCR.
                raise StageError(
                    f"page {prepared.page}: {engine_problem} "
                    f"(on_low_ocr: {policy.on_low_ocr})"
                )
            if policy.on_low_ocr == "fail":
                raise StageError(
                    f"page {prepared.page}: {low_ocr_reason} "
                    "(on_low_ocr: fail)"
                )
            if policy.on_low_ocr == "redact_all":
                plan.action = "redact_all"
                prepared.warnings.extend(page_warnings)
                warnings.extend(page_warnings)
                warnings.extend(
                    _apply_redact_all(
                        config,
                        prepared,
                        plan,
                        target_doc=target_doc,
                        reference_doc=reference_doc,
                        validated=validated,
                    )
                )
                continue

        plan.review_required = True
        try:
            candidates, _mapped, detection_warnings = detect_candidates_union(
                observation.ocr.text,
                word_boxes(
                    target_page,
                    observation.ocr,
                    min_confidence=_effective_min_ocr_confidence(policy),
                ),
                page=prepared.page,
                page_type=prepared.match.page_type,
                transform=prepared.transform,
                registration=prepared.registration,
                config=config,
                detectors=list(policy.detectors),
                language=config.pii.language,
                model=config.pii.model,
                min_confidence=policy.min_confidence,
                ocr_engine=observation.ocr.engine,
            )
        except MissingDependency as exc:
            reason = f"a configured PII detector is unavailable: {exc}"
            page_warnings.append(f"page {prepared.page}: {reason}")
            plan.escalated = True
            plan.escalation_reason = reason
            plan.review_required = True
            if policy.on_low_ocr != "redact_all":
                raise StageError(
                    f"page {prepared.page}: {reason} "
                    f"(on_low_ocr: {policy.on_low_ocr})"
                ) from exc
            plan.action = "redact_all"
            prepared.warnings.extend(page_warnings)
            warnings.extend(page_warnings)
            warnings.extend(
                _apply_redact_all(
                    config,
                    prepared,
                    plan,
                    target_doc=target_doc,
                    reference_doc=reference_doc,
                    validated=validated,
                )
            )
            continue

        page_warnings.extend(
            f"page {prepared.page}: {warning}" for warning in detection_warnings
        )
        filtered = _filter_candidates(candidates, policy, region, prepared)
        detection_entries.append(
            _DetectionEntry(
                prepared=prepared,
                plan=plan,
                policy=policy,
                candidates=filtered,
                applied=True,
            )
        )
        prepared.warnings.extend(page_warnings)
        warnings.extend(page_warnings)

    _finalize_detection_entries(config, detection_entries)
    return dedupe(warnings)


def _apply_redact_all(
    config: Config,
    prepared: PreparedPage,
    plan: ParsePlan,
    *,
    target_doc: pymupdf.Document | None,
    reference_doc: pymupdf.Document | None,
    validated: set[str],
) -> list[str]:
    """Append the whole-region runtime field for one page (or fallback)."""
    warnings: list[str] = []
    target_page = _target_page(target_doc, prepared.page)
    policy: ParsePolicy | None = None
    reference_page: pymupdf.Page | None = None
    reference_rect: list[float] | None = None
    if not plan.fallback:
        page_type = prepared.match.page_type
        policy = config.parse_policy(page_type)
        if policy is None:
            return warnings
        template = config.page_template(page_type or "")
        if (
            reference_doc is not None
            and template is not None
            and 1 <= template.reference_page <= reference_doc.page_count
        ):
            reference_page = reference_doc[template.reference_page - 1]
            reference_rect = [
                0.0,
                0.0,
                float(reference_page.rect.width),
                float(reference_page.rect.height),
            ]
        if policy.page_type not in validated:
            validate_region_against_fields(config, reference_page, policy)
            validated.add(policy.page_type)
        if policy.region is not None:
            if prepared.registration is None:
                raise StageError(
                    f"page {prepared.page}: the {policy.page_type!r} parse "
                    "region requires registration, but the page has none"
                )
            if prepared.registration.warning:
                raise StageError(
                    f"page {prepared.page}: cannot map the "
                    f"{policy.page_type!r} parse region because registration "
                    f"quality is insufficient ({prepared.registration.warning})"
                )

    box_ref, box_target, box_source = region_box_for_page(
        config=config,
        prepared=prepared,
        region=policy.region if policy is not None else plan.region_ref,
        target_page=target_page,
        reference_rect=reference_rect,
        fallback=plan.fallback,
    )
    _validate_mapped_overlap(
        prepared,
        box_target,
        policy.page_type if policy is not None else None,
    )
    prepared.fields.append(
        build_redact_all_field(
            prepared=prepared,
            plan=plan,
            box_ref=box_ref,
            box_target=box_target,
            box_source=box_source,
        )
    )
    plan.region_target = list(box_target)
    if plan.fallback:
        message = (
            f"page {prepared.page}: page type could not be determined; the "
            f"dynamic fallback redacted the page ({plan.redaction_style}) "
            "and requires review"
        )
        prepared.warnings.append(message)
        warnings.append(message)
    return warnings


def _observation_for_policy(
    config: Config,
    prepared: PreparedPage,
    policy: ParsePolicy,
    target_page: pymupdf.Page,
    region: list[float],
) -> tuple[ObservedPage, str | None]:
    """Return the observation that detection should use.

    ``always`` forces the policy engine unless the current observation already
    used it.  ``auto`` keeps enough native text inside the detection region and
    otherwise runs the policy engine.  ``never`` reuses the existing
    observation (no new OCR).
    """
    observed = prepared.observation
    if observed is None:
        raise StageError(
            f"page {prepared.page}: detection needs the page observation"
        )
    stale_frame = _observation_frame_is_stale(prepared, observed)
    if policy.ocr == "never":
        if stale_frame:
            # prepare_page retried without the content crop after OCR ran.
            # Keep only native text so word boxes are not in a stale frame.
            updated, _extraction = reobserve_with_policy(
                config,
                target_page,
                observed,
                ocr_mode="never",
                ocr_engine="native",
            )
            prepared.observation = updated
            return updated, None
        return observed, None

    desired = policy.ocr_engine or "rapidocr"
    if policy.ocr == "always":
        if observed.ocr.engine == desired and not stale_frame:
            return observed, None
        updated, extraction = reobserve_with_policy(
            config,
            target_page,
            observed,
            ocr_mode="always",
            ocr_engine=desired,
        )
        prepared.observation = updated
        return updated, _engine_problem(desired, extraction)

    # auto: keep a real OCR result from the same engine, or enough native text
    # inside the detection region.  Page-wide native text is not enough: a
    # printed header can mask a raster body that still needs OCR.
    if observed.ocr.engine != "native":
        if observed.ocr.engine == desired and not stale_frame:
            return observed, None
    elif (
        _native_chars_in_region(prepared, observed, target_page, region)
        >= config.recognition.ocr_min_chars
    ):
        return observed, None

    updated, extraction = reobserve_with_policy(
        config,
        target_page,
        observed,
        ocr_mode="always",
        ocr_engine=desired,
    )
    prepared.observation = updated
    return updated, _engine_problem(desired, extraction)


def _native_chars_in_region(
    prepared: PreparedPage,
    observed: ObservedPage,
    target_page: pymupdf.Page,
    region: list[float],
) -> int:
    """Count native characters whose mapped boxes intersect ``region``."""
    chars = 0
    for text, box, _confidence in word_entries(target_page, observed.ocr):
        if len(box) != 4:
            continue
        if _overlap_area(prepared.transform.map_box(box), region) > 0.0:
            chars += len(text.strip())
    return chars


def _observation_frame_is_stale(
    prepared: PreparedPage,
    observed: ObservedPage,
) -> bool:
    """An external OCR result is tied to the preprocess frame it ran on."""
    return (
        observed.ocr.engine != "native"
        and observed.preprocess.transform != prepared.transform
    )


def _engine_problem(desired: str, extraction: Any) -> str | None:
    if extraction.ocr.engine == desired:
        return None
    details = "; ".join(extraction.warnings) or "the engine returned no text"
    return f"requested OCR engine {desired!r} did not run ({details})"


def _effective_min_ocr_confidence(policy: ParsePolicy) -> float:
    if policy.min_ocr_confidence is not None:
        return float(policy.min_ocr_confidence)
    return DEFAULT_MIN_OCR_CONFIDENCE


def _low_ocr_reason(policy: ParsePolicy, stats: _OcrStats) -> str | None:
    """Return why a detected page is too weak to trust, or None."""
    threshold = _effective_min_ocr_confidence(policy)
    if stats.word_count == 0:
        return "no OCR words were found inside the detection region"
    if stats.median_confidence is not None and stats.median_confidence < threshold:
        return (
            f"median OCR confidence {stats.median_confidence:.2f} is below "
            f"{threshold:.2f}"
        )
    if (
        stats.ink_fraction > policy.low_ocr_ink_fraction
        and stats.word_count < policy.min_ocr_words
    ):
        return (
            f"the region contains ink ({stats.ink_fraction:.3f}) but only "
            f"{stats.word_count} OCR word(s)"
        )
    return None


def _region_stats(
    prepared: PreparedPage,
    target_page: pymupdf.Page,
    observation: ObservedPage,
    region: list[float],
    dpi: int,
) -> _OcrStats:
    entries = word_entries(target_page, observation.ocr)
    if observation.ocr.engine == "native":
        entries = [
            (text, prepared.transform.map_box(box), confidence)
            for text, box, confidence in entries
            if len(box) == 4
        ]
    inside = [
        (text, box, confidence)
        for text, box, confidence in entries
        if len(box) == 4 and _overlap_area(box, region) > 0.0
    ]
    confidences = [
        float(confidence) for _text, _box, confidence in inside if confidence is not None
    ]
    image = normalized_target_image(target_page, observation.preprocess, dpi)
    return _OcrStats(
        word_count=len(inside),
        median_confidence=median(confidences) if confidences else None,
        ink_fraction=_region_ink_fraction(image, region, dpi),
    )


def _region_ink_fraction(image: np.ndarray, region: list[float], dpi: int) -> float:
    array = np.asarray(image)
    if array.size == 0:
        return 0.0
    if array.ndim == 3:
        gray = (
            0.299 * array[:, :, 0]
            + 0.587 * array[:, :, 1]
            + 0.114 * array[:, :, 2]
        ).astype(np.uint8)
    else:
        gray = array.astype(np.uint8)
    height, width = gray.shape[:2]
    x0 = max(0, min(width, int(round(pt_to_px(region[0], dpi)))))
    y0 = max(0, min(height, int(round(pt_to_px(region[1], dpi)))))
    x1 = max(0, min(width, int(round(pt_to_px(region[2], dpi)))))
    y1 = max(0, min(height, int(round(pt_to_px(region[3], dpi)))))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    roi = gray[y0:y1, x0:x1]
    paper = estimate_paper_gray(gray, (x0, y0, x1, y1))
    ink = np.abs(roi.astype(np.int16) - int(paper)) > INK_DELTA
    return float(ink.mean()) if ink.size else 0.0


def _filter_candidates(
    candidates: list[PiiCandidate],
    policy: ParsePolicy,
    region: list[float],
    prepared: PreparedPage,
) -> list[PiiCandidate]:
    """Keep candidates inside the policy region and outside static fields."""
    allowed_types = (
        {pii_type.casefold() for pii_type in policy.types}
        if policy.types is not None
        else None
    )
    static_boxes = [
        resolved.box
        for resolved in prepared.fields
        if resolved.field.source not in ("runtime_parse", "runtime_pii")
        and resolved.status is None
        and len(resolved.box) == 4
    ]
    kept: list[PiiCandidate] = []
    for candidate in candidates:
        box = candidate.box_target
        if len(box) != 4:
            continue
        confidence = float(candidate.confidence or 0.0)
        if policy.min_confidence is not None and confidence < policy.min_confidence:
            continue
        if allowed_types is not None and candidate.pii_type.casefold() not in allowed_types:
            continue
        if _overlap_area(box, region) <= _MIN_OVERLAP_AREA:
            continue
        if any(_overlap_area(box, static) > _MIN_OVERLAP_AREA for static in static_boxes):
            continue
        kept.append(candidate)
    return kept


def _finalize_detection_entries(
    config: Config,
    entries: list[_DetectionEntry],
) -> None:
    """Infer entity grouping, store candidate rows and build runtime fields."""
    if not entries:
        return
    flat: list[dict[str, Any]] = []
    for entry in entries:
        rows: list[dict[str, Any]] = []
        for candidate in entry.candidates:
            row = candidate.to_dict()
            row["auto_masked"] = bool(entry.applied)
            row["parse_action"] = "redact_detected"
            row["page_type"] = entry.prepared.match.page_type
            rows.append(row)
        entry.prepared.pii_candidates = rows
        flat.extend(rows)
    if flat:
        infer_entities(
            flat,
            existing_keys=(
                field.generator.get("key")
                for field in config.fields
                if field.generator.get("key")
            ),
            threshold=config.pii.entity_match_threshold,
        )
    for entry in entries:
        if not entry.applied:
            continue
        for index, candidate in enumerate(entry.candidates, start=1):
            entry.prepared.fields.append(
                build_detected_field(
                    prepared=entry.prepared,
                    plan=entry.plan,
                    policy=entry.policy,
                    candidate=candidate,
                    index=index,
                )
            )
        entry.plan.detections = len(entry.candidates)


def build_redact_all_field(
    *,
    prepared: PreparedPage,
    plan: ParsePlan,
    box_ref: list[float],
    box_target: list[float],
    box_source: list[float],
) -> ResolvedField:
    """Build the ephemeral ``runtime_parse`` region field for one page."""
    page_type = prepared.match.page_type
    field_page_type = page_type or FALLBACK_PAGE_TYPE
    name = (
        f"fallback_redaction_p{prepared.page}"
        if plan.fallback
        else f"{field_page_type}_redaction_p{prepared.page}"
    )
    field = FieldConfig(
        name=name,
        page=prepared.page,
        kind="region",
        page_type=field_page_type,
        box=list(box_ref),
        generator={"type": "blank"},
        erase_graphics="touched",
        redaction_style=plan.redaction_style,
        source="runtime_parse",
        page_explicit=True,
    )
    return ResolvedField(
        field=field,
        box=list(box_target),
        page_type=page_type,
        reference_page=prepared.reference_page,
        box_source=list(box_source),
    )


def build_detected_field(
    *,
    prepared: PreparedPage,
    plan: ParsePlan,
    policy: ParsePolicy,
    candidate: PiiCandidate,
    index: int,
) -> ResolvedField:
    """Build one ephemeral ``runtime_pii`` blank field for a detected span."""
    page_type = prepared.match.page_type
    field_page_type = page_type or FALLBACK_PAGE_TYPE
    box_ref = candidate.box_ref if len(candidate.box_ref) == 4 else candidate.box_target
    field = FieldConfig(
        name=f"runtime_pii_p{prepared.page}_{index}",
        page=prepared.page,
        kind="blank",
        page_type=field_page_type,
        box=[float(value) for value in box_ref],
        generator={"type": "blank"},
        redaction_style=policy.redaction_style,
        source="runtime_pii",
        pii_type=candidate.pii_type,
        confidence=float(candidate.confidence or 0.0),
        page_explicit=True,
    )
    return ResolvedField(
        field=field,
        box=[float(value) for value in candidate.box_target],
        page_type=page_type,
        reference_page=prepared.reference_page,
        box_source=[float(value) for value in candidate.box_source],
    )


def validate_region_against_fields(
    config: Config,
    reference_page: pymupdf.Page | None,
    policy: ParsePolicy,
) -> None:
    """Fail closed when a static field would sit under the dynamic bar.

    The check uses reference-page points and runs once per page type per run.
    A whole-page region (``region`` omitted) is only valid for a page type with
    no static fields.
    """
    fields = config.fields_for_page_type(policy.page_type)
    if policy.region is None:
        if fields:
            names = ", ".join(field.name for field in fields)
            raise StageError(
                f"page type {policy.page_type!r} has a whole-page dynamic region "
                f"but also static field(s) {names}; configure "
                f"parse.pages[{policy.page_type!r}].region outside those fields"
            )
        return

    region = list(policy.region)
    if reference_page is not None:
        width = float(reference_page.rect.width)
        height = float(reference_page.rect.height)
        x0, y0, x1, y1 = region
        if x0 < -1.0 or y0 < -1.0 or x1 > width + 1.0 or y1 > height + 1.0:
            raise StageError(
                f"parse.pages[{policy.page_type!r}].region {region} is outside "
                f"the reference page ({width:.1f} x {height:.1f})"
            )

    overlapping = [
        field.name
        for field in fields
        if _overlap_area(field.box, region) > _MIN_OVERLAP_AREA
    ]
    if overlapping:
        raise StageError(
            f"static field(s) {', '.join(overlapping)} intersect the "
            f"{policy.page_type!r} dynamic parse region {region}"
        )


def region_box_for_page(
    *,
    config: Config,
    prepared: PreparedPage,
    region: list[float] | None,
    target_page: pymupdf.Page | None,
    reference_rect: list[float] | None,
    fallback: bool,
) -> tuple[list[float], list[float], list[float]]:
    """Return ``(box_ref, box_target, box_source)`` for a region field.

    A configured region is in reference-page points for a recognized page, so
    it is mapped through registration.  For a fallback page it is in the
    normalized target frame, and all three boxes are the target box.  An
    omitted region always means the whole normalized target page, which needs
    no registration mapping.
    """
    width, height = _normalized_size(prepared, target_page)
    if region is None:
        box_target = [0.0, 0.0, width, height]
        box_source = _unmap_box(prepared, box_target)
        box_ref = (
            list(reference_rect)
            if reference_rect is not None and not fallback
            else list(box_target)
        )
        return box_ref, box_target, box_source

    if fallback:
        box_target = [float(value) for value in region]
        box_source = _unmap_box(prepared, box_target)
        return list(box_target), box_target, box_source

    if prepared.registration is None or target_page is None:
        raise StageError(
            f"page {prepared.page}: cannot map the configured parse region "
            "without registration and a target page"
        )
    box_target = _map_reference_region(config, prepared, region, target_page)
    box_source = _unmap_box(prepared, box_target)
    return [float(value) for value in region], box_target, box_source


def detection_region(
    config: Config,
    prepared: PreparedPage,
    policy: ParsePolicy,
    target_page: pymupdf.Page | None,
) -> tuple[list[float], list[str]]:
    """Return the target-frame region used to scope detection.

    The configured region is reference-page points, so it needs registration.
    Detection boxes live on the target page, so a missing or poor registration
    is not fatal: fall back to the whole normalized page and warn.  The result
    is a superset of the intended region, never a smaller one.
    """
    width, height = _normalized_size(prepared, target_page)
    whole = [0.0, 0.0, width, height]
    if policy.region is None:
        return whole, []
    if target_page is None or prepared.registration is None:
        return whole, [
            f"page {prepared.page}: the {policy.page_type!r} detection region "
            "cannot be mapped without registration; using the whole page for "
            "detection"
        ]
    if prepared.registration.warning:
        return whole, [
            f"page {prepared.page}: the {policy.page_type!r} detection region "
            f"cannot be mapped reliably ({prepared.registration.warning}); "
            "using the whole page for detection"
        ]
    try:
        box = _map_reference_region(config, prepared, policy.region, target_page)
    except StageError as exc:
        return whole, [
            f"{exc}; using the whole page for detection"
        ]
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0 or x1 <= 0.0 or y1 <= 0.0 or x0 >= width or y0 >= height:
        return whole, [
            f"page {prepared.page}: the {policy.page_type!r} detection region "
            f"{box} is outside the normalized page; using the whole page"
        ]
    return [
        max(0.0, x0),
        max(0.0, y0),
        min(width, x1),
        min(height, y1),
    ], []


def _map_reference_region(
    config: Config,
    prepared: PreparedPage,
    region: list[float],
    target_page: pymupdf.Page,
) -> list[float]:
    mapping_field = FieldConfig(
        name=f"{prepared.match.page_type}_parse_region_p{prepared.page}",
        page=prepared.page,
        kind="region",
        page_type=prepared.match.page_type or FALLBACK_PAGE_TYPE,
        box=[float(value) for value in region],
        generator={"type": "blank"},
        erase_graphics="touched",
        redaction_style="bar",
        source="runtime_parse",
        page_explicit=True,
    )
    mapped, _score, warning = resolve_field_box(
        mapping_field,
        target_page,
        config,
        prepared.registration,
        Path("."),
    )
    if warning:
        raise StageError(
            f"page {prepared.page}: could not map the "
            f"{prepared.match.page_type!r} parse region: {warning}"
        )
    if mapped is None or len(mapped) != 4:
        raise StageError(
            f"page {prepared.page}: the {prepared.match.page_type!r} parse "
            "region could not be resolved on the target page"
        )
    return [float(value) for value in mapped]


def _target_page(
    target_doc: pymupdf.Document | None,
    page_number: int,
) -> pymupdf.Page | None:
    if target_doc is None or page_number < 1 or page_number > target_doc.page_count:
        return None
    return target_doc[page_number - 1]


def _normalized_size(
    prepared: PreparedPage,
    target_page: pymupdf.Page | None,
) -> tuple[float, float]:
    width = prepared.transform.normalized_width
    height = prepared.transform.normalized_height
    if width is None or height is None:
        if target_page is None:
            raise StageError(
                f"page {prepared.page}: cannot determine the parse region page size"
            )
        width = float(target_page.rect.width)
        height = float(target_page.rect.height)
    if width <= 0 or height <= 0:
        raise StageError(
            f"page {prepared.page}: invalid parse region page size "
            f"{width:.1f} x {height:.1f}"
        )
    return float(width), float(height)


def _unmap_box(prepared: PreparedPage, box: list[float]) -> list[float]:
    return [float(value) for value in prepared.transform.unmap_box(box)]


def _validate_mapped_overlap(
    prepared: PreparedPage,
    region_target: list[float],
    page_type: str | None,
) -> None:
    """Catch a mapped region that would cover a mapped static field."""
    for resolved in prepared.fields:
        if resolved.status or resolved.field.source in ("runtime_parse", "runtime_pii"):
            continue
        if len(resolved.box) != 4:
            continue
        if _overlap_area(resolved.box, region_target) > _MIN_OVERLAP_AREA:
            label = page_type or "fallback"
            raise StageError(
                f"page {prepared.page}: static field {resolved.field.name} "
                f"intersects the {label!r} dynamic parse region after registration"
            )


def _overlap_area(first: list[float], second: list[float]) -> float:
    """Return the intersection area of two ``[x0, y0, x1, y1]`` boxes."""
    if len(first) != 4 or len(second) != 4:
        return 0.0
    x0 = max(float(first[0]), float(second[0]))
    y0 = max(float(first[1]), float(second[1]))
    x1 = min(float(first[2]), float(second[2]))
    y1 = min(float(first[3]), float(second[3]))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


__all__ = [
    "DEFAULT_MIN_OCR_CONFIDENCE",
    "FALLBACK_PAGE_TYPE",
    "ParsePlan",
    "apply_dynamic_parse",
    "build_detected_field",
    "build_redact_all_field",
    "detection_region",
    "plan_for_page",
    "region_box_for_page",
    "validate_region_against_fields",
]
