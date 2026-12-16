"""Generate fixture PDFs for fauxform tests."""

from __future__ import annotations

import io
import math
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

SAMPLES = Path(__file__).parent


def make_multipage_statement(path: Path, dx: float = 0.0, dy: float = 0.0) -> None:
    """Four-page statement: summary, two transaction pages, signature.

    ``dx``/``dy`` shift the page content in points so tests can exercise
    per-page registration without regenerating the layout.
    """
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter

    def x(value: float) -> float:
        return value + dx

    def y(top: float) -> float:
        return height - top + dy

    def page(
        title: str,
        rows: list[tuple[str, str]],
        footer: str,
        signature_line: bool = False,
    ) -> None:
        c.setFont("Helvetica-Bold", 14)
        c.drawString(x(72), y(60), "MULTIPAGE STATEMENT")
        c.setFont("Helvetica-Bold", 12)
        c.drawString(x(72), y(92), title)
        c.setFont("Helvetica", 10)
        top = 160
        for label, value in rows:
            c.drawString(x(72), y(top), label)
            c.drawString(x(232), y(top), value)
            c.line(x(230), y(top + 2), x(430), y(top + 2))
            top += 30
        if signature_line:
            c.drawString(x(72), y(330), "Signature:")
            c.line(x(232), y(328), x(500), y(328))
        c.setFont("Helvetica", 9)
        c.drawString(x(72), y(740), footer)
        c.showPage()

    page(
        "Account summary",
        [
            ("Statement period:", "January 2026"),
            ("Holder name:", "Kaleb Smith"),
            ("Account number:", "1234 5678 9012"),
            ("Current balance:", "$1,234.56"),
        ],
        "Form MP-1 · summary",
    )
    page(
        "Transactions",
        [
            ("Beginning balance:", "$1,234.56"),
            ("Merchant:", "Example Store"),
            ("Amount:", "$42.10"),
            ("Ending balance:", "$1,192.46"),
        ],
        "Form MP-1 · transactions A",
    )
    page(
        "Transactions",
        [
            ("Beginning balance:", "$2,345.67"),
            ("Merchant:", "Second Store"),
            ("Amount:", "$13.37"),
            ("Ending balance:", "$2,332.30"),
        ],
        "Form MP-1 · transactions B",
    )
    page(
        "Signature",
        [
            ("Authorized signer:", "Kaleb Smith"),
            ("Date:", "03/15/1985"),
            ("Title:", "Account holder"),
        ],
        "Form MP-1 · signature",
        signature_line=True,
    )
    c.save()


def make_text_form(path: Path) -> None:
    """PDF with a text layer and form rules/underlines."""
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter

    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, height - 72, "Form 4471-C")

    # Form labels and values.
    c.setFont("Helvetica", 10)
    c.drawString(72, height - 120, "Holder name:")
    c.drawString(222, height - 120, "Kaleb Smith")
    # Underline / rule.
    c.line(222, height - 122, 340, height - 122)
    c.line(222, height - 120, 222, height - 106)

    c.drawString(72, height - 150, "Account number:")
    c.drawString(222, height - 150, "1234 5678 9012")
    c.line(222, height - 152, 360, height - 152)

    c.drawString(72, height - 180, "Date of birth:")
    c.drawString(222, height - 180, "03/15/1985")
    c.line(222, height - 182, 300, height - 182)

    c.drawString(72, height - 210, "Signature:")
    # Signature line.
    c.line(222, height - 212, 400, height - 212)

    c.save()


def make_scan_form(path: Path) -> None:
    """300 dpi image-only PDF (rasterised version of text form)."""
    # First build a text PDF, then rasterise page 1 at 300 dpi.
    tmp = io.BytesIO()
    c = canvas.Canvas(tmp, pagesize=letter)
    width, height = letter

    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, height - 72, "Form 4471-C")

    c.setFont("Helvetica", 10)
    c.drawString(72, height - 120, "Holder name:")
    c.drawString(222, height - 120, "Kaleb Smith")
    c.line(222, height - 122, 340, height - 122)
    c.line(222, height - 120, 222, height - 106)

    c.drawString(72, height - 150, "Account number:")
    c.drawString(222, height - 150, "1234 5678 9012")
    c.line(222, height - 152, 360, height - 152)

    c.drawString(72, height - 180, "Date of birth:")
    c.drawString(222, height - 180, "03/15/1985")
    c.line(222, height - 182, 300, height - 182)

    c.drawString(72, height - 210, "Signature:")
    c.line(222, height - 212, 400, height - 212)
    c.save()

    doc = pymupdf.open(stream=tmp.getvalue(), filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(dpi=300)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

    # Save as image-only PDF.
    new_doc = pymupdf.open()
    new_page = new_doc.new_page(width=letter[0], height=letter[1])
    bio = io.BytesIO()
    img.save(bio, format="PNG")
    new_page.insert_image(new_page.rect, stream=bio.getvalue())
    new_doc.save(str(path), deflate=True)
    new_doc.close()
    doc.close()


def make_registered_scan(path: Path) -> None:
    """Scan with a known affine transform for registration tests."""
    base = make_scan_image()
    h, w = base.shape[:2]

    # Build transform: rotate 1.5°, scale 0.99, shift (20, 20).
    angle = math.radians(1.5)
    scale = 0.99
    cx, cy = w / 2, h / 2
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    # Matrix for scaling+rotation about center.
    M = np.array(
        [
            [scale * cos_a, -scale * sin_a, cx - scale * (cx * cos_a - cy * sin_a) + 20],
            [scale * sin_a, scale * cos_a, cy - scale * (cx * sin_a + cy * cos_a) + 20],
        ],
        dtype=np.float32,
    )
    warped = cv2.warpAffine(base, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=(255, 255, 255))

    new_doc = pymupdf.open()
    new_page = new_doc.new_page(width=letter[0], height=letter[1])
    bio = io.BytesIO()
    Image.fromarray(warped).save(bio, format="PNG")
    new_page.insert_image(new_page.rect, stream=bio.getvalue())
    new_doc.save(str(path), deflate=True)
    new_doc.close()


def make_scan_image() -> np.ndarray:
    """Return a 300 dpi RGB image of the form."""
    tmp = io.BytesIO()
    c = canvas.Canvas(tmp, pagesize=letter)
    width, height = letter
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, height - 72, "Form 4471-C")
    c.setFont("Helvetica", 10)
    c.drawString(72, height - 120, "Holder name:")
    c.drawString(222, height - 120, "Kaleb Smith")
    c.line(222, height - 122, 340, height - 122)
    c.line(222, height - 120, 222, height - 106)
    c.drawString(72, height - 150, "Account number:")
    c.drawString(222, height - 150, "1234 5678 9012")
    c.line(222, height - 152, 360, height - 152)
    c.drawString(72, height - 180, "Date of birth:")
    c.drawString(222, height - 180, "03/15/1985")
    c.line(222, height - 182, 300, height - 182)
    c.drawString(72, height - 210, "Signature:")
    c.line(222, height - 212, 400, height - 212)
    c.save()

    doc = pymupdf.open(stream=tmp.getvalue(), filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(dpi=300)
    img = np.array(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
    doc.close()
    return img


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    make_text_form(SAMPLES / "form4471c.pdf")
    make_text_form(SAMPLES / "form4471c_text.pdf")
    make_scan_form(SAMPLES / "form4471c_scan.pdf")
    make_registered_scan(SAMPLES / "form4471c_registered.pdf")
    make_multipage_statement(SAMPLES / "multipage_statement.pdf")
    make_multipage_statement(
        SAMPLES / "multipage_statement_shifted.pdf",
        dx=8.0,
        dy=6.0,
    )
    try:
        from .real_forms import make_realistic_samples
    except ImportError:
        from real_forms import make_realistic_samples
    make_realistic_samples()
    try:
        from .notes import make_notes_samples
    except ImportError:
        from notes import make_notes_samples
    make_notes_samples()
    print("samples generated")


if __name__ == "__main__":
    main()
