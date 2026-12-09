"""Native PyMuPDF text extraction."""

from __future__ import annotations

import pymupdf

from formmask_ocr.types import OcrLine, OcrPage, OcrWord


class NativeTextEngine:
    """Extract the existing PDF text layer without running OCR."""

    name = "native"

    def extract(
        self,
        page: pymupdf.Page,
        *,
        image: object | None = None,
        dpi: int = 300,
    ) -> OcrPage:
        del image, dpi
        words = []
        for word in page.get_text("words"):
            x0, y0, x1, y1, text, _block, _line, _word = word
            words.append(
                OcrWord(
                    text=str(text),
                    box=[float(x0), float(y0), float(x1), float(y1)],
                    confidence=None,
                )
            )

        lines: list[OcrLine] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                line_text = "".join(str(span.get("text", "")) for span in spans)
                bbox = line.get("bbox", [0.0, 0.0, 0.0, 0.0])
                lines.append(
                    OcrLine(
                        text=line_text,
                        box=[float(value) for value in bbox],
                    )
                )

        rect = page.rect
        return OcrPage(
            page=page.number + 1,
            width=rect.width,
            height=rect.height,
            text=page.get_text("text"),
            words=words,
            lines=lines,
            engine=self.name,
        )
