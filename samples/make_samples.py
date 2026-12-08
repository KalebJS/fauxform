"""Generate fixture PDFs for formmask tests."""

from __future__ import annotations

import io
import math
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


SAMPLES = Path(__file__).parent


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
    print("samples generated")


if __name__ == "__main__":
    main()
