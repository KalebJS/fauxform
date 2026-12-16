"""RapidOCR adapter (optional ``fauxform-ocr[rapidocr]`` extra)."""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from fauxform_core.render import page_to_numpy
from fauxform_ocr.errors import MissingDependency
from fauxform_ocr.types import OcrLine, OcrPage, OcrWord

_WORD = re.compile(r"\S+")


class RapidOcrEngine:
    """Extract text with the bundled RapidOCR ONNX models.

    RapidOCR reports line-level boxes only.  Each line is split into word
    tokens and the line box is sliced proportionally by character offset, so
    a word-level PII span (for example an account number after its label)
    does not have to mask the whole line.
    """

    name = "rapidocr"

    def __init__(self) -> None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise MissingDependency(
                "rapidocr_onnxruntime is not installed; install fauxform-ocr[rapidocr]"
            ) from exc
        self._engine = RapidOCR()

    def extract(
        self,
        page: pymupdf.Page,
        *,
        image: Any | None = None,
        dpi: int = 300,
    ) -> OcrPage:
        import numpy as np

        if image is None:
            image = page_to_numpy(page, dpi=dpi)
        array = np.asarray(image)
        if array.ndim == 3 and array.shape[2] == 3:
            # RapidOCR follows OpenCV's BGR convention.
            array = np.ascontiguousarray(array[:, :, ::-1])

        output = self._engine(array)
        if isinstance(output, tuple):
            output = output[0]
        if output is None:
            output = []
        elif hasattr(output, "boxes") and hasattr(output, "txts"):
            output = list(zip(output.boxes, output.txts, output.scores))

        scale = 72.0 / dpi
        lines: list[OcrLine] = []
        for item in output:
            box, text, score = _coerce_item(item)
            text = str(text).strip()
            if not text:
                continue
            points = np.asarray(box, dtype=float).reshape(-1, 2)
            x0 = float(points[:, 0].min()) * scale
            y0 = float(points[:, 1].min()) * scale
            x1 = float(points[:, 0].max()) * scale
            y1 = float(points[:, 1].max()) * scale
            confidence = float(score) if score is not None else None
            words = [
                OcrWord(
                    text=token.group(0),
                    box=[
                        x0 + (x1 - x0) * (token.start() / len(text)),
                        y0,
                        x0 + (x1 - x0) * (token.end() / len(text)),
                        y1,
                    ],
                    confidence=confidence,
                )
                for token in _WORD.finditer(text)
            ]
            lines.append(
                OcrLine(
                    text=text,
                    box=[x0, y0, x1, y1],
                    words=words,
                )
            )
        lines.sort(key=lambda line: (line.box[1], line.box[0]))

        height, width = array.shape[:2]
        warnings = [] if lines else ["rapidocr returned no text"]
        return OcrPage(
            page=page.number + 1,
            width=width * scale,
            height=height * scale,
            text="\n".join(line.text for line in lines),
            words=[word for line in lines for word in line.words],
            lines=lines,
            engine=self.name,
            warnings=warnings,
        )


def _coerce_item(item: Any) -> tuple[Any, Any, Any]:
    """Accept both list-style and object-style RapidOCR results."""
    if isinstance(item, (list, tuple)) and len(item) >= 3:
        return item[0], item[1], item[2]
    return (
        getattr(item, "box", getattr(item, "boxes", None)),
        getattr(item, "text", getattr(item, "txt", "")),
        getattr(item, "score", None),
    )
