"""OCR result types shared by native and external engines."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class OcrWord:
    text: str
    box: list[float]
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "box": self.box,
            "confidence": self.confidence,
        }


@dataclass
class OcrLine:
    text: str
    box: list[float]
    words: list[OcrWord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "box": self.box,
            "words": [word.to_dict() for word in self.words],
        }


@dataclass
class OcrPage:
    page: int
    width: float
    height: float
    text: str
    words: list[OcrWord] = field(default_factory=list)
    lines: list[OcrLine] = field(default_factory=list)
    engine: str = "native"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "width": self.width,
            "height": self.height,
            "text": self.text,
            "words": [word.to_dict() for word in self.words],
            "lines": [line.to_dict() for line in self.lines],
            "engine": self.engine,
            "warnings": self.warnings,
        }
