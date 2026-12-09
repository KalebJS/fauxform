"""Tesseract OCR adapter (optional ``formmask-ocr[tesseract]`` extra)."""

from __future__ import annotations

from typing import Any

import pymupdf

from formmask_core.render import page_to_numpy
from formmask_ocr.errors import MissingDependency
from formmask_ocr.types import OcrLine, OcrPage, OcrWord


class TesseractEngine:
    """Extract words and lines with a local Tesseract binary."""

    name = "tesseract"

    def __init__(self, language: str = "eng") -> None:
        try:
            import pytesseract
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise MissingDependency(
                "pytesseract is not installed; install formmask-ocr[tesseract]"
            ) from exc

        try:
            pytesseract.get_tesseract_version()
        except Exception as exc:  # pragma: no cover - depends on local binary
            raise MissingDependency(
                "the tesseract binary is not available; install tesseract or "
                "disable recognition.ocr"
            ) from exc

        self._pytesseract = pytesseract
        self.language = language

    def extract(
        self,
        page: pymupdf.Page,
        *,
        image: Any | None = None,
        dpi: int = 300,
    ) -> OcrPage:
        import numpy as np
        from PIL import Image
        from pytesseract import Output

        if image is None:
            image = page_to_numpy(page, dpi=dpi)
        array = np.asarray(image)
        if array.ndim == 3:
            pil_image = Image.fromarray(array)
        else:
            pil_image = Image.fromarray(array).convert("RGB")

        data = self._pytesseract.image_to_data(
            pil_image,
            lang=self.language,
            output_type=Output.DICT,
            config=f"--dpi {dpi}",
        )
        scale = 72.0 / dpi
        groups: dict[tuple[int, int, int], list[tuple[OcrWord, float, float]]] = {}
        word_count = len(data.get("text", []))
        for index in range(word_count):
            text = str(data["text"][index]).strip()
            if not text:
                continue
            left = float(data["left"][index])
            top = float(data["top"][index])
            width = float(data["width"][index])
            height = float(data["height"][index])
            confidence_raw = data.get("conf", [None] * word_count)[index]
            try:
                confidence = float(confidence_raw) / 100.0
            except (TypeError, ValueError):
                confidence = None
            if confidence is not None and confidence < 0:
                confidence = None
            word = OcrWord(
                text=text,
                box=[
                    left * scale,
                    top * scale,
                    (left + width) * scale,
                    (top + height) * scale,
                ],
                confidence=confidence,
            )
            key = (
                int(data["block_num"][index]),
                int(data["par_num"][index]),
                int(data["line_num"][index]),
            )
            groups.setdefault(key, []).append((word, top, left))

        lines: list[OcrLine] = []
        for items in groups.values():
            items.sort(key=lambda item: (item[2], item[1]))
            words = [item[0] for item in items]
            x0 = min(word.box[0] for word in words)
            y0 = min(word.box[1] for word in words)
            x1 = max(word.box[2] for word in words)
            y1 = max(word.box[3] for word in words)
            lines.append(
                OcrLine(
                    text=" ".join(word.text for word in words),
                    box=[x0, y0, x1, y1],
                    words=words,
                )
            )
        lines.sort(key=lambda line: (line.box[1], line.box[0]))

        height, width = array.shape[:2]
        warnings = [] if lines else ["tesseract returned no text"]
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
