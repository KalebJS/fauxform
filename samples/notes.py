"""Deterministic freeform-notes fixtures for dynamic parse tests.

The packet has five base pages: summary, transactions, notes, signature and
attachment.  The notes body is a raster image, so the header and the date /
signature stay in the text layer while the handwritten (or typed) body has no
extractable text.  Variants add notes continuation pages, continuation headers,
typed notes and an extra unrecognized page.

Run ``python samples/notes.py --write-configs`` after changing the layout to
regenerate ``examples/notes/notes.yaml``.
"""

from __future__ import annotations

import argparse
import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
import pymupdf
import yaml
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

SAMPLES = Path(__file__).resolve().parent
GENERATED = SAMPLES / "generated"
EXAMPLES = SAMPLES.parent / "examples" / "notes"

PAGE_WIDTH, PAGE_HEIGHT = letter
# Reference-page points, top-left origin, y down.  The printed header sits
# above the region and the printed date/signature sit below it.
NOTES_REGION = [36.0, 90.0, 576.0, 740.0]

BODY_DPI = 200
HANDWRITTEN_LINES = 8
TYPED_LINES = (
    "Call from Dana Brooks on 03/15/2026 about the account.",
    "Callback 503-555-0147 or dana.brooks@example.com.",
    "Mailing address 4821 Cedar Ridge Road, Portland, OR 97205.",
    "Account 1234 5678 9012; SSN 987-65-4321.",
    "Reference NP-2026-0014. Follow up on Monday.",
)


def _y(top: float) -> float:
    """Convert a top-left y coordinate to reportlab's bottom-left y."""
    return PAGE_HEIGHT - top


def _draw_header(c: canvas.Canvas, section: str) -> None:
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, _y(46), "FORM NP-1")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(72, _y(66), section)


def _draw_prepared_by(c: canvas.Canvas, name: str = "Kaleb Smith") -> None:
    c.setFont("Helvetica", 9)
    c.drawString(72, _y(84), "Prepared by:")
    c.drawString(140, _y(84), name)


def _draw_summary_page(c: canvas.Canvas) -> None:
    _draw_header(c, "Account summary")
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(120), "Holder name:")
    c.drawString(180, _y(120), "Kaleb Smith")
    c.line(178, _y(123), 320, _y(123))
    c.drawString(72, _y(150), "Statement period:")
    c.drawString(200, _y(150), "February 2026")
    c.line(198, _y(153), 340, _y(153))
    c.setFont("Helvetica", 9)
    c.drawString(72, _y(760), "Form NP-1 · summary")


def _draw_transactions_page(c: canvas.Canvas) -> None:
    _draw_header(c, "Transactions")
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(120), "Merchant:")
    c.drawString(180, _y(120), "Example Store")
    c.line(178, _y(123), 420, _y(123))
    c.drawString(72, _y(150), "Amount:")
    c.drawString(180, _y(150), "$42.10")
    c.line(178, _y(153), 320, _y(153))
    c.drawString(72, _y(180), "Memo:")
    c.drawString(180, _y(180), "Quarterly service fee")
    c.line(178, _y(183), 440, _y(183))
    c.setFont("Helvetica", 9)
    c.drawString(72, _y(760), "Form NP-1 · transactions")


def _draw_notes_page(
    c: canvas.Canvas,
    *,
    header: str,
    body_image: Image.Image | None,
    body_text: bool,
    first_page: bool,
) -> None:
    _draw_header(c, header)
    _draw_prepared_by(c)
    x0, y0, x1, y1 = NOTES_REGION
    if body_image is not None:
        c.drawImage(
            ImageReader(body_image),
            x0,
            _y(y1),
            width=x1 - x0,
            height=y1 - y0,
            preserveAspectRatio=False,
            mask=None,
        )
    elif body_text:
        c.setFont("Helvetica", 10.5)
        top = y0 + 36
        for line in TYPED_LINES:
            c.drawString(72, _y(top), line)
            top += 24
    if not first_page:
        return
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(752), "Date:")
    c.drawString(112, _y(752), "03/15/1985")
    c.line(110, _y(755), 230, _y(755))
    c.drawString(72, _y(774), "Signature:")
    c.drawString(170, _y(774), "Kaleb Smith")
    c.line(168, _y(777), 500, _y(777))


def _draw_signature_page(c: canvas.Canvas) -> None:
    _draw_header(c, "Authorization")
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(120), "Authorized signer:")
    c.drawString(200, _y(120), "Kaleb Smith")
    c.line(198, _y(123), 380, _y(123))
    c.drawString(72, _y(150), "Date:")
    c.drawString(140, _y(150), "03/15/1985")
    c.line(138, _y(153), 280, _y(153))
    c.drawString(72, _y(210), "Signature:")
    c.drawString(210, _y(208), "Kaleb Smith")
    c.line(208, _y(211), 500, _y(211))
    c.setFont("Helvetica", 9)
    c.drawString(72, _y(760), "Form NP-1 · authorization")


def _draw_attachment_page(c: canvas.Canvas) -> None:
    _draw_header(c, "Attachment")
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(120), "Reference:")
    c.drawString(180, _y(120), "NP-2026-0014")
    c.line(178, _y(123), 380, _y(123))
    c.drawString(72, _y(160), "Attached: statement reprint and service confirmation.")
    c.setFont("Helvetica", 9)
    c.drawString(72, _y(760), "Form NP-1 · attachment")


def _draw_unrecognized_page(c: canvas.Canvas) -> None:
    _draw_header(c, "Miscellaneous")
    c.setFont("Helvetica", 10)
    c.drawString(72, _y(120), "Incident reference 8842.")
    c.drawString(72, _y(146), "Reviewed by facilities on 02/02/2027.")
    c.drawString(72, _y(172), "No follow-up action was requested.")


def _handwritten_body_image(seed: int) -> Image.Image:
    """Render deterministic squiggle strokes that simulate handwriting."""
    x0, y0, x1, y1 = NOTES_REGION
    width = int(round((x1 - x0) * BODY_DPI / 72))
    height = int(round((y1 - y0) * BODY_DPI / 72))
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    rng = np.random.default_rng(seed)
    margin_x = int(round(36 * BODY_DPI / 72))
    line_gap = (height - 2 * margin_x) / HANDWRITTEN_LINES

    for line_index in range(HANDWRITTEN_LINES):
        baseline = margin_x + (line_index + 0.65) * line_gap
        x = margin_x + int(rng.integers(0, int(0.05 * width)))
        limit = width - margin_x
        while x < limit - 20:
            word_width = int(rng.integers(int(0.05 * width), int(0.13 * width)))
            word_width = min(word_width, limit - x)
            if word_width < 20:
                break
            steps = max(24, word_width)
            t = np.linspace(0.0, 1.0, steps)
            amplitude = line_gap * float(rng.uniform(0.10, 0.20))
            frequency = float(rng.uniform(2.2, 4.4))
            phase = float(rng.uniform(0.0, 2.0 * math.pi))
            wobble = amplitude * 0.35 * np.sin(
                2.0 * math.pi * frequency * 2.6 * t + phase * 1.7
            )
            ys = (
                baseline
                + amplitude * np.sin(2.0 * math.pi * frequency * t + phase)
                + wobble
            )
            xs = x + t * word_width
            points = np.stack([xs, ys], axis=1).astype(np.int32)
            cv2.polylines(
                image,
                [points],
                isClosed=False,
                color=(24, 24, 24),
                thickness=2,
                lineType=cv2.LINE_AA,
            )
            x += word_width + int(rng.integers(int(0.015 * width), int(0.035 * width)))

    return Image.fromarray(image)


def _typed_body_image(lines: tuple[str, ...] = TYPED_LINES) -> Image.Image:
    """Render printed notes as a raster image so the body stays image-backed."""
    x0, y0, x1, y1 = NOTES_REGION
    width = x1 - x0
    height = y1 - y0
    stream = io.BytesIO()
    source = canvas.Canvas(stream, pagesize=(width, height))
    source.setFont("Helvetica", 10.5)
    top = height - 42
    for line in lines:
        source.drawString(36, top, line)
        top -= 24
    source.save()

    doc = pymupdf.open(stream=stream.getvalue(), filetype="pdf")
    try:
        pix = doc[0].get_pixmap(dpi=BODY_DPI)
        return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    finally:
        doc.close()


@dataclass(frozen=True)
class NotesPage:
    header: str
    body: Literal["handwritten", "raster_text", "text"]
    seed: int
    first: bool


def _make_document(
    path: Path,
    notes_pages: tuple[NotesPage, ...],
    *,
    extra_unrecognized: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    _draw_summary_page(c)
    c.showPage()
    _draw_transactions_page(c)
    c.showPage()
    for spec in notes_pages:
        body_image = None
        if spec.body == "handwritten":
            body_image = _handwritten_body_image(spec.seed)
        elif spec.body == "raster_text":
            body_image = _typed_body_image()
        _draw_notes_page(
            c,
            header=spec.header,
            body_image=body_image,
            body_text=spec.body == "text",
            first_page=spec.first,
        )
        c.showPage()
    _draw_signature_page(c)
    c.showPage()
    _draw_attachment_page(c)
    c.showPage()
    if extra_unrecognized:
        _draw_unrecognized_page(c)
        c.showPage()
    c.save()


def _base_notes() -> tuple[NotesPage, ...]:
    return (NotesPage("Notes", "handwritten", 101, True),)


def _continuation_notes(header: str) -> tuple[NotesPage, ...]:
    return (
        NotesPage("Additional information", "handwritten", 101, True),
        NotesPage(header, "handwritten", 111, False),
        NotesPage(header, "handwritten", 121, False),
    )


def make_notes_samples() -> list[Path]:
    """Generate every notes fixture PDF and return the written paths."""
    documents: dict[str, tuple[tuple[NotesPage, ...], bool]] = {
        "notes_base.pdf": (_base_notes(), False),
        "notes_long.pdf": (
            (
                NotesPage("Notes", "handwritten", 101, True),
                NotesPage("Notes", "handwritten", 111, False),
                NotesPage("Notes", "handwritten", 121, False),
            ),
            False,
        ),
        "notes_headers.pdf": (_continuation_notes("Notes (continued)"), False),
        "notes_fallback.pdf": (_base_notes(), True),
        "notes_typed.pdf": ((NotesPage("Notes", "raster_text", 101, True),), False),
        "notes_text.pdf": ((NotesPage("Notes", "text", 101, True),), False),
    }
    outputs: list[Path] = []
    for name, (pages, extra) in documents.items():
        path = GENERATED / name
        _make_document(path, pages, extra_unrecognized=extra)
        outputs.append(path)
    return outputs


# ---------------------------------------------------------------------------
# Config generation


@dataclass(frozen=True)
class FieldSpec:
    name: str
    page_type: str
    reference_page: int
    kind: str
    value: str
    within: tuple[float, float, float, float]
    generator: dict[str, Any]
    pin: int | None = None
    erase_graphics: str | None = None


FIELD_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "summary_holder",
        "summary",
        1,
        "text",
        "Kaleb Smith",
        (160.0, 105.0, 400.0, 135.0),
        {"type": "person_name", "key": "holder"},
    ),
    FieldSpec(
        "summary_period",
        "summary",
        1,
        "text",
        "February 2026",
        (180.0, 135.0, 400.0, 165.0),
        {"type": "constant", "value": "March 2026"},
    ),
    FieldSpec(
        "transactions_merchant",
        "transactions",
        2,
        "text",
        "Example Store",
        (160.0, 105.0, 450.0, 135.0),
        {"type": "company"},
    ),
    FieldSpec(
        "transactions_amount",
        "transactions",
        2,
        "text",
        "$42.10",
        (160.0, 135.0, 400.0, 165.0),
        {"type": "constant", "value": "$57.20"},
    ),
    FieldSpec(
        "notes_prepared_by",
        "notes",
        3,
        "text",
        "Kaleb Smith",
        (120.0, 70.0, 400.0, 92.0),
        {"type": "person_name", "key": "holder"},
    ),
    FieldSpec(
        "notes_date",
        "notes",
        3,
        "text",
        "03/15/1985",
        (100.0, 740.0, 300.0, 762.0),
        {"type": "date", "format": "%m/%d/%Y"},
        pin=3,
    ),
    FieldSpec(
        "notes_signature",
        "notes",
        3,
        "region",
        "Kaleb Smith",
        (160.0, 762.0, 520.0, 790.0),
        {"type": "signature_scribble", "key": "holder"},
        pin=3,
        erase_graphics="bands",
    ),
    FieldSpec(
        "signature_signer",
        "signature",
        4,
        "text",
        "Kaleb Smith",
        (180.0, 105.0, 500.0, 135.0),
        {"type": "person_name", "key": "holder"},
    ),
    FieldSpec(
        "signature_date",
        "signature",
        4,
        "text",
        "03/15/1985",
        (110.0, 135.0, 350.0, 165.0),
        {"type": "date", "format": "%m/%d/%Y"},
    ),
    FieldSpec(
        "signature_scribble",
        "signature",
        4,
        "region",
        "Kaleb Smith",
        (190.0, 195.0, 520.0, 218.0),
        {"type": "signature_scribble", "key": "holder"},
        erase_graphics="bands",
    ),
    FieldSpec(
        "attachment_reference",
        "attachment",
        5,
        "text",
        "NP-2026-0014",
        (160.0, 105.0, 450.0, 135.0),
        {"type": "constant", "value": "NP-2026-0117"},
    ),
)


def _normalize(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _value_box(
    page: pymupdf.Page,
    value: str,
    within: tuple[float, float, float, float],
) -> list[float]:
    """Return the union of spans containing ``value`` inside ``within``."""
    target = _normalize(value)
    search = pymupdf.Rect(within)
    boxes: list[list[float]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                token = _normalize(str(span.get("text") or ""))
                if not token or target not in token:
                    continue
                box = pymupdf.Rect(span["bbox"])
                if not box.intersects(search):
                    continue
                boxes.append([box.x0, box.y0, box.x1, box.y1])
    if not boxes:
        raise RuntimeError(f"could not locate {value!r} on page {page.number + 1}")
    union = [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]
    padded = [
        max(0.0, union[0] - 0.4),
        max(0.0, union[1] - 0.4),
        min(PAGE_WIDTH, union[2] + 0.4),
        min(PAGE_HEIGHT, union[3] + 0.4),
    ]
    return [round(value, 1) for value in padded]


def _config_dict(boxes: dict[str, list[float]]) -> dict[str, Any]:
    rules = [
        {"page_type": "summary", "text_any": ["Account summary"]},
        {"page_type": "transactions", "text_any": ["Transactions"]},
        {"page_type": "notes", "text_any": ["Notes", "Additional information"]},
        {"page_type": "signature", "text_any": ["Authorized signer"]},
        {"page_type": "attachment", "text_any": ["Attachment"]},
    ]
    fields: list[dict[str, Any]] = []
    for spec in FIELD_SPECS:
        row: dict[str, Any] = {
            "name": spec.name,
            "page_type": spec.page_type,
            "kind": spec.kind,
            "box": list(boxes[spec.name]),
            "generator": dict(spec.generator),
        }
        if spec.pin is not None:
            row["page"] = spec.pin
        if spec.erase_graphics is not None:
            row["erase_graphics"] = spec.erase_graphics
        fields.append(row)
    return {
        "version": 2,
        "name": "notes-packet",
        "reference": {
            "pdf": "samples/generated/notes_base.pdf",
            "dpi": 150,
            "pages": {
                "summary": 1,
                "transactions": 2,
                "notes": 3,
                "signature": 4,
                "attachment": 5,
            },
        },
        "recognition": {
            "ocr": "auto",
            "ocr_engine": "rapidocr",
            "ocr_min_chars": 20,
            "labels": {
                "summary": ["Account summary"],
                "transactions": ["Transactions"],
                "notes": ["Notes", "Additional information"],
                "signature": ["Authorization"],
                "attachment": ["Attachment"],
            },
            "rules": rules,
            "sequence": [
                {"page_type": "summary"},
                {"page_type": "transactions"},
                {"page_type": "notes", "repeat": True},
                {"page_type": "signature", "optional": True},
                {"page_type": "attachment", "optional": True},
            ],
            # The fallback fixture is intentionally unrecognized; see Phase 1.
            "layout_fallback": False,
            "min_confidence": 0.6,
        },
        "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
        "parse": {
            "pages": {
                "notes": {
                    "mode": "dynamic",
                    "action": "redact_all",
                    "redaction_style": "bar",
                    "region": list(NOTES_REGION),
                    "ocr": "always",
                    "ocr_engine": "rapidocr",
                    "detectors": ["forms", "regex"],
                    "types": [
                        "person",
                        "phone",
                        "email",
                        "ssn",
                        "account",
                        "date",
                        "address",
                    ],
                    "min_confidence": 0.65,
                    "min_ocr_confidence": 0.75,
                    "on_low_ocr": "redact_all",
                }
            },
            "fallback": {
                "mode": "off",
                "action": "redact_all",
                "redaction_style": "bar",
            },
        },
        "fields": fields,
    }


def write_config() -> Path:
    """Regenerate ``examples/notes/notes.yaml`` from the base fixture."""
    reference = GENERATED / "notes_base.pdf"
    if not reference.exists():
        make_notes_samples()
    doc = pymupdf.open(str(reference))
    try:
        boxes = {
            spec.name: _value_box(
                doc[spec.reference_page - 1],
                spec.value,
                spec.within,
            )
            for spec in FIELD_SPECS
        }
    finally:
        doc.close()
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    target = EXAMPLES / "notes.yaml"
    header = (
        "# Generated by samples/notes.py --write-configs.\n"
        "# Regenerate the fixture PDFs with `python samples/make_samples.py`.\n"
    )
    target.write_text(
        header
        + yaml.safe_dump(
            _config_dict(boxes),
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-configs",
        action="store_true",
        help="rewrite examples/notes/notes.yaml from the base fixture",
    )
    args = parser.parse_args(argv)
    outputs = make_notes_samples()
    if args.write_configs:
        outputs.append(write_config())
    for path in outputs:
        print(path.relative_to(SAMPLES.parent))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
