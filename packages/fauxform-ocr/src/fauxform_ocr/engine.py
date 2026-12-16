"""OCR engine selection and native/OCR text policy."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import pymupdf

from fauxform_ocr.base import OcrEngine
from fauxform_ocr.errors import MissingDependency
from fauxform_ocr.native import NativeTextEngine
from fauxform_ocr.types import OcrPage

MODES = ("auto", "never", "always")
ENGINES = ("auto", "native", "tesseract", "rapidocr")


@lru_cache(maxsize=1)
def _rapidocr_engine() -> OcrEngine:
    """Return the process-wide RapidOCR engine.

    ``RapidOcrEngine`` loads ONNX sessions on construction, so a run with
    several dynamic pages must reuse one instance.  ``lru_cache`` also keeps
    the import path lazy: environments without the optional extra never
    touch ``fauxform_ocr.rapidocr``.
    """
    from fauxform_ocr.rapidocr import RapidOcrEngine

    return RapidOcrEngine()


def clear_engine_cache() -> None:
    """Drop cached engine instances.  Tests call this between fakes."""
    _rapidocr_engine.cache_clear()


@dataclass
class OcrExtraction:
    """Text extraction result plus provenance for the manifest."""

    ocr: OcrPage
    text_source: str
    warnings: list[str] = field(default_factory=list)

    @property
    def used_ocr(self) -> bool:
        return self.ocr.engine not in ("native",)


def get_engine(kind: str = "auto", language: str = "eng") -> OcrEngine:
    """Return an OCR engine.

    ``auto`` prefers a real OCR engine when one is installed and falls back to
    native text.  Callers that require OCR should inspect the returned engine
    name and treat ``native`` as a fallback.  ``language`` is the Tesseract
    language code; RapidOCR uses its bundled model.
    """
    if kind not in ENGINES:
        raise ValueError(f"Unknown OCR engine {kind!r}; expected one of {ENGINES}")

    if kind == "native":
        return NativeTextEngine()

    if kind in ("auto", "tesseract"):
        try:
            from fauxform_ocr.tesseract import TesseractEngine

            return TesseractEngine(language=language)
        except Exception:
            if kind == "tesseract":
                raise

    if kind in ("auto", "rapidocr"):
        try:
            return _rapidocr_engine()
        except Exception:
            if kind == "rapidocr":
                raise

    return NativeTextEngine()


def available_engines() -> list[str]:
    """Return the OCR engine names usable in this environment."""
    available = ["native"]
    try:
        get_engine("tesseract")
    except Exception:  # noqa: BLE001 - availability probe
        pass
    else:
        available.append("tesseract")
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001 - optional package probe
        pass
    else:
        available.append("rapidocr")
    return available


def extract_text(
    page: pymupdf.Page,
    *,
    mode: str = "auto",
    engine: str = "auto",
    min_native_chars: int = 20,
    image: Any | None = None,
    dpi: int = 300,
    native: OcrPage | None = None,
    language: str = "eng",
) -> OcrExtraction:
    """Extract text according to the configured OCR policy.

    ``auto`` uses the native text layer when it has at least
    ``min_native_chars`` characters, otherwise it runs the first available
    external engine.  ``always`` runs the external engine even when native text
    exists.  ``never`` keeps the native text layer only.  Callers that already
    extracted native text can pass ``native`` to avoid a second pass.
    """
    if mode not in MODES:
        raise ValueError(f"Unknown OCR mode {mode!r}; expected one of {MODES}")
    if engine not in ENGINES:
        raise ValueError(f"Unknown OCR engine {engine!r}; expected one of {ENGINES}")

    if native is None:
        native = NativeTextEngine().extract(page)
    native_text = native.text.strip()

    if mode == "never":
        return OcrExtraction(ocr=native, text_source=native.engine)

    if mode == "auto" and len(native_text) >= max(0, int(min_native_chars)):
        return OcrExtraction(ocr=native, text_source=native.engine)

    warnings: list[str] = []
    try:
        selected = get_engine(engine, language=language)
    except Exception as exc:  # noqa: BLE001 - optional extras fail in many ways
        warnings.append(str(exc))
        return OcrExtraction(ocr=native, text_source=native.engine, warnings=warnings)

    if selected.name == "native":
        warnings.append(
            "no external OCR engine is available; falling back to native text"
        )
        return OcrExtraction(ocr=native, text_source=native.engine, warnings=warnings)

    try:
        result = selected.extract(page, image=image, dpi=dpi)
    except Exception as exc:  # noqa: BLE001 - OCR extras fail in many ways
        warnings.append(f"{selected.name} OCR failed: {type(exc).__name__}: {exc}")
        return OcrExtraction(ocr=native, text_source=native.engine, warnings=warnings)

    warnings.extend(result.warnings)
    if not result.text.strip() and native_text:
        warnings.append(
            f"{selected.name} returned no text; keeping the native text layer"
        )
        return OcrExtraction(ocr=native, text_source=native.engine, warnings=warnings)
    return OcrExtraction(ocr=result, text_source=result.engine, warnings=_dedupe(warnings))


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


__all__ = [
    "ENGINES",
    "MODES",
    "MissingDependency",
    "OcrEngine",
    "OcrExtraction",
    "available_engines",
    "clear_engine_cache",
    "extract_text",
    "get_engine",
]
