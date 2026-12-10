"""Config parsing and validation."""

from __future__ import annotations

import math
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from formmask_core.schemas import PageTemplate

KINDS = ("text", "blank", "region", "overlay_image")
GENERATORS = (
    "person_name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "digits",
    "date",
    "address",
    "street",
    "city",
    "state",
    "zip",
    "city_state_zip",
    "apt",
    "initial",
    "company",
    "template",
    "pick",
    "constant",
    "blank",
    "signature_scribble",
)

# Keep in sync with formmask_generators.values.TEMPLATE_ATTRIBUTES.  The
# generators package is a leaf, so the list is mirrored here rather than
# importing across the boundary.
TEMPLATE_ATTRIBUTES = frozenset(
    {
        "first",
        "first_name",
        "fname",
        "last",
        "last_name",
        "lname",
        "middle",
        "middle_initial",
        "mname",
        "full_name",
        "name",
        "email",
        "phone",
        "address",
        "street",
        "city",
        "state",
        "zip",
        "city_state_zip",
        "company",
        "apt",
        "date",
    }
)


def _coerce_bool(key: str, value: Any, default: bool) -> bool:
    """Accept real booleans and common quoted forms, but never truthiness."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "yes", "on", "1"):
        return True
    if text in ("false", "no", "off", "0"):
        return False
    raise ValueError(f"{key} must be a boolean, got {value!r}")


@dataclass
class AnchorConfig:
    patch: str
    search: list[float] | None = None

    def __post_init__(self) -> None:
        if not str(self.patch).strip():
            raise ValueError("anchor.patch must not be empty")
        if self.search is None:
            return
        if len(self.search) != 4:
            raise ValueError(
                "anchor.search must have 4 values [x, y, width, height], "
                f"got {self.search!r}"
            )
        try:
            values = [float(value) for value in self.search]
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"anchor.search must contain numeric values, got {self.search!r}"
            ) from exc
        if not all(math.isfinite(value) for value in values):
            raise ValueError(
                f"anchor.search values must be finite, got {self.search!r}"
            )
        if values[2] <= 0 or values[3] <= 0:
            raise ValueError(
                "anchor.search width and height must be positive "
                f"(x, y, width, height), got {self.search!r}"
            )
        self.search = values


@dataclass
class FieldConfig:
    name: str
    page: int
    kind: str
    page_type: str
    box: list[float]
    anchor: AnchorConfig | None = None
    generator: dict[str, Any] = field(default_factory=dict)
    verify: bool = True
    font_size_pt: float | None = None
    erase_graphics: Literal["bands", "touched", "none"] = "bands"
    source: str = "manual"
    pii_type: str | None = None
    confidence: float | None = None
    page_explicit: bool = False

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"Unknown kind {self.kind!r} for field {self.name}")
        if not isinstance(self.page_type, str) or not self.page_type.strip():
            raise ValueError(
                f"field {self.name} must declare a non-empty page_type"
            )
        if int(self.page) != self.page or self.page < 1:
            raise ValueError(
                f"field {self.name} page must be an integer >= 1, got {self.page!r}"
            )
        self.page = int(self.page)
        if not isinstance(self.generator, dict):
            raise ValueError(
                f"generator for field {self.name} must be a mapping, "
                f"got {type(self.generator).__name__}"
            )
        gtype = self.generator.get("type", "blank")
        if gtype not in GENERATORS:
            raise ValueError(f"Unknown generator {gtype!r} for field {self.name}")

        raw_key = self.generator.get("key")
        if raw_key is not None:
            if not isinstance(raw_key, str):
                raise ValueError(
                    f"generator key for field {self.name} must be a string, "
                    f"got {raw_key!r}"
                )
            key = raw_key.strip()
            if key:
                self.generator["key"] = key
            else:
                self.generator.pop("key", None)

        if gtype == "template":
            if not self.generator.get("key"):
                raise ValueError(
                    f"field {self.name} uses a template generator and must "
                    "declare a non-empty generator.key entity"
                )
            template = self.generator.get("template")
            if not isinstance(template, str) or not template.strip():
                raise ValueError(
                    f"template for field {self.name} must be a non-empty string"
                )
            try:
                parsed = list(string.Formatter().parse(template))
            except ValueError as exc:
                raise ValueError(
                    f"template for field {self.name} is malformed: {exc}"
                ) from exc
            for _, field_name, _, _ in parsed:
                if field_name is None:
                    continue
                base = field_name.split("[", 1)[0].split(".", 1)[0]
                if not base or base not in TEMPLATE_ATTRIBUTES:
                    raise ValueError(
                        f"template for field {self.name} references unknown "
                        f"entity attribute {base!r}"
                    )

        if len(self.box) != 4:
            raise ValueError(f"box must have 4 values, got {self.box!r}")
        try:
            coords = [float(value) for value in self.box]
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"box must contain numeric coordinates, got {self.box!r}"
            ) from exc
        if not all(math.isfinite(value) for value in coords):
            raise ValueError(
                f"box coordinates must be finite, got {self.box!r}"
            )
        if coords[2] <= coords[0] or coords[3] <= coords[1]:
            raise ValueError(
                "box must have positive width and height "
                f"(x1 > x0, y1 > y0), got {self.box!r}"
            )
        if self.erase_graphics not in ("bands", "touched", "none"):
            raise ValueError(
                f"erase_graphics must be bands/touched/none, got {self.erase_graphics!r}"
            )
        if self.source not in ("manual", "auto_pii"):
            raise ValueError(f"source must be manual/auto_pii, got {self.source!r}")
        self.verify = _coerce_bool(
            f"field {self.name} verify",
            self.verify,
            True,
        )
        if self.font_size_pt is not None:
            size = float(self.font_size_pt)
            if not math.isfinite(size) or size <= 0:
                raise ValueError(
                    f"field {self.name} font_size_pt must be positive and finite, "
                    f"got {self.font_size_pt!r}"
                )
            self.font_size_pt = size


@dataclass
class RecognitionRule:
    page_type: str
    text_any: list[str] = field(default_factory=list)
    text_all: list[str] = field(default_factory=list)
    text_none: list[str] = field(default_factory=list)
    regex: list[str] = field(default_factory=list)


@dataclass
class SequenceEntry:
    page_type: str
    repeat: bool = False
    optional: bool = False

    def __post_init__(self) -> None:
        self.repeat = _coerce_bool(
            "recognition.sequence.repeat",
            self.repeat,
            False,
        )
        self.optional = _coerce_bool(
            "recognition.sequence.optional",
            self.optional,
            False,
        )


OCR_ENGINES = ("auto", "native", "tesseract", "rapidocr")
PII_DETECTORS = ("regex", "forms", "presidio")


@dataclass
class RecognitionConfig:
    ocr: str = "auto"
    rules: list[RecognitionRule] = field(default_factory=list)
    sequence: list[SequenceEntry] = field(default_factory=list)
    layout_fallback: bool = True
    min_confidence: float = 0.6
    page_map: dict[int, str] = field(default_factory=dict)
    ocr_engine: str = "auto"
    ocr_min_chars: int = 20
    ocr_language: str = "eng"

    def __post_init__(self) -> None:
        if self.ocr not in ("auto", "never", "always"):
            raise ValueError(f"recognition.ocr must be auto/never/always, got {self.ocr!r}")
        if self.ocr_engine not in OCR_ENGINES:
            raise ValueError(
                "recognition.ocr_engine must be "
                f"{'/'.join(OCR_ENGINES)}, got {self.ocr_engine!r}"
            )
        if int(self.ocr_min_chars) != self.ocr_min_chars or self.ocr_min_chars < 0:
            raise ValueError(
                f"recognition.ocr_min_chars must be a non-negative integer, "
                f"got {self.ocr_min_chars!r}"
            )
        if not str(self.ocr_language).strip():
            raise ValueError("recognition.ocr_language must not be empty")
        if self.ocr == "always" and self.ocr_engine == "native":
            raise ValueError(
                "recognition.ocr_engine cannot be native when recognition.ocr is always"
            )
        self.layout_fallback = _coerce_bool(
            "recognition.layout_fallback",
            self.layout_fallback,
            True,
        )
        threshold = float(self.min_confidence)
        if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
            raise ValueError(
                "recognition.min_confidence must be between 0 and 1, "
                f"got {self.min_confidence!r}"
            )
        self.min_confidence = threshold
        normalized_map: dict[int, str] = {}
        for page, page_type in self.page_map.items():
            page_number = int(page)
            if page_number < 1:
                raise ValueError(
                    f"recognition.page_map keys must be >= 1, got {page!r}"
                )
            if not str(page_type).strip():
                raise ValueError(
                    f"recognition.page_map[{page!r}] must name a page type"
                )
            normalized_map[page_number] = str(page_type)
        self.page_map = normalized_map


@dataclass
class PreprocessConfig:
    auto_rotate: bool = True
    crop: str = "content"
    deskew: str = "straighten"
    perspective: bool = False
    perspective_quad: list[float] | None = None
    margin_pt: float = 6.0

    def __post_init__(self) -> None:
        if self.crop not in ("off", "content"):
            raise ValueError(f"preprocess.crop must be off/content, got {self.crop!r}")
        if self.deskew not in ("straighten", "rotate-back", "off"):
            raise ValueError(
                "preprocess.deskew must be straighten/rotate-back/off, "
                f"got {self.deskew!r}"
            )
        if self.perspective_quad is not None:
            values = [float(value) for value in self.perspective_quad]
            if len(values) != 8:
                raise ValueError(
                    "preprocess.perspective_quad must have 8 values "
                    f"(4 x/y corners), got {len(values)}"
                )
            if not all(math.isfinite(value) for value in values):
                raise ValueError("preprocess.perspective_quad values must be finite")
            self.perspective_quad = values

        self.auto_rotate = _coerce_bool(
            "preprocess.auto_rotate",
            self.auto_rotate,
            True,
        )
        self.perspective = _coerce_bool(
            "preprocess.perspective",
            self.perspective,
            False,
        )
        margin = float(self.margin_pt)
        if not math.isfinite(margin) or margin < 0:
            raise ValueError(
                "preprocess.margin_pt must be a non-negative finite number, "
                f"got {self.margin_pt!r}"
            )
        self.margin_pt = margin


@dataclass
class PiiConfig:
    detector: str = "forms"
    language: str = "en"
    model: str | None = None
    min_confidence: float | None = None
    scan_on_run: bool = False
    entity_match_threshold: float = 0.8

    def __post_init__(self) -> None:
        if self.detector not in PII_DETECTORS:
            raise ValueError(
                f"pii.detector must be {'/'.join(PII_DETECTORS)}, got {self.detector!r}"
            )
        if not str(self.language).strip():
            raise ValueError("pii.language must not be empty")
        self.scan_on_run = _coerce_bool(
            "pii.scan_on_run",
            self.scan_on_run,
            False,
        )
        if self.min_confidence is not None:
            threshold = float(self.min_confidence)
            if not 0.0 <= threshold <= 1.0:
                raise ValueError(
                    f"pii.min_confidence must be between 0 and 1, got {threshold!r}"
                )
            object.__setattr__(self, "min_confidence", threshold)
        match_threshold = float(self.entity_match_threshold)
        if not 0.0 <= match_threshold <= 1.0:
            raise ValueError(
                "pii.entity_match_threshold must be between 0 and 1, "
                f"got {self.entity_match_threshold!r}"
            )
        object.__setattr__(self, "entity_match_threshold", match_threshold)


@dataclass
class Config:
    version: int
    name: str
    reference: dict[str, Any]
    defaults: dict[str, Any]
    fields: list[FieldConfig]
    raw: dict[str, Any]
    page_templates: list[PageTemplate] = field(default_factory=list)
    recognition: RecognitionConfig = field(default_factory=RecognitionConfig)
    preprocess: PreprocessConfig = field(default_factory=PreprocessConfig)
    pii: PiiConfig = field(default_factory=PiiConfig)

    @property
    def reference_pdf(self) -> Path:
        return Path(self.reference["pdf"])

    @property
    def default_reference_page(self) -> int:
        """Reference page of ``page_1``, else the first declared page type."""
        for template in self.page_templates:
            if template.page_type == "page_1":
                return template.reference_page
        if self.page_templates:
            return self.page_templates[0].reference_page
        return 1

    @property
    def reference_dpi(self) -> int:
        return int(self.reference.get("dpi", 150))

    @property
    def reference_pages(self) -> dict[str, int]:
        return {template.page_type: template.reference_page for template in self.page_templates}

    def page_template(self, page_type: str) -> PageTemplate | None:
        for template in self.page_templates:
            if template.page_type == page_type:
                return template
        return None

    def fields_for_page_type(self, page_type: str) -> list[FieldConfig]:
        return [field for field in self.fields if field.page_type == page_type]

    def get_default(self, key: str, default: Any = None) -> Any:
        return self.defaults.get(key, default)


def _validate_defaults(defaults: dict[str, Any]) -> None:
    if not isinstance(defaults, dict):
        raise ValueError("defaults must be a mapping")
    raw_score = defaults.get("min_anchor_score")
    if raw_score is not None:
        try:
            score = float(raw_score)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"defaults.min_anchor_score must be numeric, got {raw_score!r}"
            ) from exc
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError(
                "defaults.min_anchor_score must be between 0 and 1, "
                f"got {raw_score!r}"
            )
    raw_radius = defaults.get("search_radius")
    if raw_radius is not None:
        try:
            radius = float(raw_radius)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"defaults.search_radius must be numeric, got {raw_radius!r}"
            ) from exc
        if not math.isfinite(radius) or radius < 0:
            raise ValueError(
                "defaults.search_radius must be a non-negative finite number, "
                f"got {raw_radius!r}"
            )


def _require_positive_int(value: Any, key: str) -> int:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{key} must be an integer >= 1, got {value!r}"
        ) from exc
    if not math.isfinite(numeric) or numeric != int(numeric) or numeric < 1:
        raise ValueError(f"{key} must be an integer >= 1, got {value!r}")
    return int(numeric)


def _parse_page_templates(reference: dict[str, Any]) -> list[PageTemplate]:
    if "page" in reference:
        raise ValueError(
            "reference.page is no longer supported; declare reference.pages "
            "with at least one page type, e.g. reference.pages: {page_1: 1}"
        )
    pages = reference.get("pages")
    if not isinstance(pages, dict) or not pages:
        raise ValueError(
            "reference.pages must declare at least one page type"
        )
    templates = []
    for page_type, page_number in pages.items():
        if not str(page_type).strip():
            raise ValueError("reference.pages keys must name a page type")
        templates.append(
            PageTemplate(
                str(page_type),
                _require_positive_int(
                    page_number, f"reference.pages[{page_type!r}]"
                ),
            )
        )
    return templates


def _parse_field(
    fd: dict[str, Any],
    page_types: dict[str, int],
    base_dir: Path | None = None,
) -> FieldConfig:
    anchor = None
    if "anchor" in fd:
        a = fd["anchor"]
        if not isinstance(a, dict):
            raise ValueError(
                f"field {fd.get('name')!r} anchor must be a mapping, "
                f"got {type(a).__name__}"
            )
        search = a.get("search")
        if search is not None:
            try:
                search = [float(x) for x in search]
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"anchor.search must contain numeric values, got {search!r}"
                ) from exc
        patch = a.get("patch")
        if not isinstance(patch, str) or not patch.strip():
            raise ValueError(
                f"field {fd.get('name')!r} anchor.patch must be a non-empty string"
            )
        anchor = AnchorConfig(patch=patch, search=search)

    page_type = fd.get("page_type")
    if page_type is None:
        raise ValueError(
            f"field {fd.get('name')!r} must declare page_type"
        )
    if not isinstance(page_type, str) or not page_type.strip():
        raise ValueError(
            f"field {fd.get('name')!r} must declare a non-empty page_type"
        )
    if page_type not in page_types:
        raise ValueError(f"Unknown page_type {page_type!r} for field {fd['name']}")

    raw_page = fd.get("page", page_types[page_type])
    try:
        numeric_page = float(raw_page)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"field {fd.get('name')!r} page must be an integer >= 1, "
            f"got {raw_page!r}"
        ) from exc
    if not math.isfinite(numeric_page) or numeric_page != int(numeric_page):
        raise ValueError(
            f"field {fd.get('name')!r} page must be an integer >= 1, "
            f"got {raw_page!r}"
        )
    page = int(numeric_page)
    raw_generator = fd.get("generator")
    if raw_generator is None:
        raw_generator = {}
    if not isinstance(raw_generator, dict):
        raise ValueError(
            f"generator for field {fd.get('name')!r} must be a mapping, "
            f"got {type(raw_generator).__name__}"
        )
    generator = dict(raw_generator)
    generator.setdefault("type", "blank")
    image = generator.get("image")
    if image and base_dir is not None:
        image_path = Path(str(image))
        if not image_path.is_absolute():
            generator["image"] = str((base_dir / image_path).resolve())
    return FieldConfig(
        name=fd["name"],
        page=page,
        kind=fd["kind"],
        box=[float(x) for x in fd["box"]],
        anchor=anchor,
        generator=generator,
        verify=_coerce_bool(
            f"field {fd.get('name')!r} verify",
            fd.get("verify"),
            True,
        ),
        font_size_pt=float(fd["font_size_pt"]) if fd.get("font_size_pt") is not None else None,
        erase_graphics=fd.get("erase_graphics", "bands"),
        page_type=page_type,
        page_explicit="page" in fd,
        source=fd.get("source", "manual"),
        pii_type=fd.get("pii_type"),
        confidence=float(fd["confidence"]) if fd.get("confidence") is not None else None,
    )


def _validate_entity_generators(fields: list[FieldConfig]) -> None:
    """Reject keyed dates whose generation options disagree.

    A keyed date is one canonical date per document.  If two date fields share
    that key but ask for different age ranges, the result would depend on
    processing order, so require one shared range.
    """
    keyed_dates: dict[str, tuple[int, int]] = {}
    for field_config in fields:
        key = field_config.generator.get("key")
        if not key or field_config.generator.get("type") != "date":
            continue
        options = (
            int(field_config.generator.get("min_age", 18)),
            int(field_config.generator.get("max_age", 90)),
        )
        previous = keyed_dates.get(key)
        if previous is not None and previous != options:
            raise ValueError(
                f"date fields sharing entity key {key!r} must use the same "
                f"min_age/max_age, got {previous} and {options}"
            )
        keyed_dates[key] = options


def _parse_recognition(
    raw: dict[str, Any],
    page_types: dict[str, int],
) -> RecognitionConfig:
    def require_page_type(page_type: str, where: str) -> str:
        if page_type not in page_types:
            raise ValueError(f"{where} refers to unknown page type {page_type!r}")
        return page_type

    rules = []
    for rd in raw.get("rules", []):
        page_type = require_page_type(
            str(rd["page_type"]),
            "recognition.rules",
        )
        rules.append(
            RecognitionRule(
                page_type=page_type,
                text_any=[str(v) for v in rd.get("text_any", [])],
                text_all=[str(v) for v in rd.get("text_all", [])],
                text_none=[str(v) for v in rd.get("text_none", [])],
                regex=[str(v) for v in rd.get("regex", [])],
            )
        )

    sequence = []
    for item in raw.get("sequence", []):
        if isinstance(item, str):
            sequence.append(SequenceEntry(page_type=item))
        elif isinstance(item, dict):
            sequence.append(
                SequenceEntry(
                    page_type=str(item["page_type"]),
                    repeat=_coerce_bool(
                        "recognition.sequence.repeat",
                        item.get("repeat"),
                        False,
                    ),
                    optional=_coerce_bool(
                        "recognition.sequence.optional",
                        item.get("optional"),
                        False,
                    ),
                )
            )
        else:
            raise ValueError(f"recognition.sequence entries must be strings or mappings: {item!r}")
    for entry in sequence:
        require_page_type(entry.page_type, "recognition.sequence")

    page_map_raw = raw.get("page_map") or {}
    if not isinstance(page_map_raw, dict):
        raise ValueError("recognition.page_map must be a mapping of page number to page type")
    page_map: dict[int, str] = {}
    for key, value in page_map_raw.items():
        page = int(key)
        page_type = str(value)
        if page < 1:
            raise ValueError(f"recognition.page_map keys must be >= 1, got {page!r}")
        if page_type not in page_types:
            raise ValueError(
                f"recognition.page_map[{page}] refers to unknown page type {page_type!r}"
            )
        page_map[page] = page_type

    return RecognitionConfig(
        ocr=str(raw.get("ocr", "auto")),
        rules=rules,
        sequence=sequence,
        layout_fallback=_coerce_bool(
            "recognition.layout_fallback",
            raw.get("layout_fallback"),
            True,
        ),
        min_confidence=float(raw.get("min_confidence", 0.6)),
        page_map=page_map,
        ocr_engine=str(raw.get("ocr_engine", "auto")),
        ocr_min_chars=int(raw.get("ocr_min_chars", 20)),
        ocr_language=str(raw.get("ocr_language", "eng")),
    )


def _parse_pii(raw: dict[str, Any]) -> PiiConfig:
    model = raw.get("model")
    min_confidence = raw.get("min_confidence")
    match_threshold = raw.get("entity_match_threshold")
    return PiiConfig(
        detector=str(raw.get("detector", "forms")),
        language=str(raw.get("language", "en")),
        model=str(model) if model not in (None, "") else None,
        min_confidence=float(min_confidence) if min_confidence is not None else None,
        scan_on_run=_coerce_bool(
            "pii.scan_on_run",
            raw.get("scan_on_run"),
            False,
        ),
        entity_match_threshold=(
            float(match_threshold) if match_threshold is not None else 0.8
        ),
    )


_CROP_ALIASES = {
    "content": "content",
    "auto": "content",
    "true": "content",
    "yes": "content",
    "on": "content",
    "1": "content",
    "off": "off",
    "none": "off",
    "false": "off",
    "no": "off",
    "0": "off",
}

_DESKEW_ALIASES = {
    "straighten": "straighten",
    "straight": "straighten",
    "auto": "straighten",
    "true": "straighten",
    "yes": "straighten",
    "on": "straighten",
    "1": "straighten",
    "rotate-back": "rotate-back",
    "rotateback": "rotate-back",
    "off": "off",
    "none": "off",
    "false": "off",
    "no": "off",
    "0": "off",
}


def _coerce_choice(
    key: str,
    value: Any,
    default: str,
    aliases: dict[str, str],
    allowed: str,
) -> str:
    if value is None:
        return default
    if isinstance(value, bool):
        value = "true" if value else "false"
    text = str(value).strip().lower().replace("_", "-").replace(" ", "-")
    if text in aliases:
        return aliases[text]
    raise ValueError(
        f"{key} must be {allowed} (booleans, auto and case-insensitive names "
        f"are accepted), got {value!r}"
    )


def _parse_preprocess(
    raw: dict[str, Any],
    defaults: dict[str, Any],
) -> PreprocessConfig:
    perspective_quad = raw.get("perspective_quad")
    if perspective_quad is not None:
        if not isinstance(perspective_quad, (list, tuple)):
            raise ValueError(
                "preprocess.perspective_quad must be a list of 8 numbers"
            )
        perspective_quad = [float(value) for value in perspective_quad]
    crop_raw = raw.get("crop")
    if crop_raw is None:
        crop_raw = defaults.get("crop")
    deskew_raw = raw.get("deskew")
    if deskew_raw is None:
        deskew_raw = defaults.get("deskew")
    return PreprocessConfig(
        auto_rotate=_coerce_bool(
            "preprocess.auto_rotate",
            raw.get("auto_rotate"),
            True,
        ),
        crop=_coerce_choice(
            "preprocess.crop",
            crop_raw,
            "content",
            _CROP_ALIASES,
            "content/off",
        ),
        deskew=_coerce_choice(
            "preprocess.deskew",
            deskew_raw,
            "straighten",
            _DESKEW_ALIASES,
            "straighten/rotate-back/off",
        ),
        perspective=_coerce_bool(
            "preprocess.perspective",
            raw.get("perspective"),
            False,
        ),
        perspective_quad=perspective_quad,
        margin_pt=float(raw.get("margin_pt", 6.0)),
    )


def _mapping_section(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(
            f"{key} must be a mapping, got {type(value).__name__}"
        )
    return value


def load_config(path: Path | str) -> Config:
    path = Path(path)
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError("config must be a mapping")

    reference = raw.get("reference", {})
    if not isinstance(reference, dict):
        raise ValueError(
            f"reference must be a mapping, got {type(reference).__name__}"
        )
    pdf = reference.get("pdf")
    if not isinstance(pdf, str) or not pdf.strip():
        raise ValueError("reference.pdf must be a non-empty string")
    # Normalize integer-like strings/numbers so Config.reference_dpi cannot
    # fail on values the validator just accepted.
    if "dpi" in reference:
        reference["dpi"] = _require_positive_int(reference["dpi"], "reference.dpi")
    defaults = raw.get("defaults", {})
    _validate_defaults(defaults)
    raw_version = raw.get("version")
    if raw_version is None:
        raise ValueError("version is required and must be 2")
    try:
        version = int(raw_version)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"version must be 2, got {raw_version!r}") from exc
    if version != 2:
        raise ValueError(
            f"config version must be 2, got {version!r}; version 1 configs "
            "are no longer supported"
        )
    page_templates = _parse_page_templates(reference)
    page_types = {template.page_type: template.reference_page for template in page_templates}

    raw_fields = raw.get("fields", [])
    if not isinstance(raw_fields, list):
        raise ValueError(
            f"fields must be a list, got {type(raw_fields).__name__}"
        )
    for fd in raw_fields:
        if not isinstance(fd, dict):
            raise ValueError(
                f"fields entries must be mappings, got {type(fd).__name__}"
            )
    fields = [_parse_field(fd, page_types, path.parent) for fd in raw_fields]
    _validate_entity_generators(fields)
    recognition = _parse_recognition(_mapping_section(raw, "recognition"), page_types)
    preprocess = _parse_preprocess(
        _mapping_section(raw, "preprocess"), defaults
    )
    pii = _parse_pii(_mapping_section(raw, "pii"))

    return Config(
        version=version,
        name=raw.get("name", "untitled"),
        reference=reference,
        defaults=defaults,
        fields=fields,
        raw=raw,
        page_templates=page_templates,
        recognition=recognition,
        preprocess=preprocess,
        pii=pii,
    )


def save_config(path: Path | str, raw: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, default_flow_style=False, sort_keys=False)
