"""Render PDF pages to/from numpy/PIL images using PyMuPDF conventions."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image


def page_to_numpy(page: pymupdf.Page, dpi: int = 150) -> np.ndarray:
    """Render page to RGB numpy array (H, W, 3), uint8."""
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return np.array(img)


def pixmap_to_numpy(pix: pymupdf.Pixmap) -> np.ndarray:
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return np.array(img)


def numpy_to_pil(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(arr)


def page_rect_in_points(page: pymupdf.Page) -> pymupdf.Rect:
    return page.rect


def pt_to_px(pt: float, dpi: int) -> float:
    return pt * dpi / 72.0


def px_to_pt(px: float, dpi: int) -> float:
    return px * 72.0 / dpi


def pdf_to_image_pdf(pdf_bytes: bytes, page_index: int, image: Image.Image) -> bytes:
    """Replace page image in a PDF without altering page geometry."""
    doc = pymupdf.open(stream=pdf_bytes)
    page = doc[page_index]
    rect = page.rect
    bio = io.BytesIO()
    # Save as PNG to preserve quality; PyMuPDF inserts as image.
    image.save(bio, format="PNG")
    img_bytes = bio.getvalue()
    # Remove existing content by replacing with a new page containing only the image.
    new_page = doc.new_page(
        width=rect.width, height=rect.height, pno=page_index + 1
    )
    new_page.insert_image(rect, stream=img_bytes)
    doc.delete_page(page_index)
    out = doc.tobytes(deflate=True, garbage=4)
    doc.close()
    return out
