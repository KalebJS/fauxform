"""Output sanitization and leak detection for masked PDFs."""

from __future__ import annotations

from typing import Any

import pymupdf


def sanitize_document(
    doc: pymupdf.Document,
    *,
    widgets_removed_earlier: int = 0,
    links_restored: int = 0,
) -> dict[str, Any]:
    """Strip share-time leakage surfaces from the masked output.

    Links are navigation, not content, so they survive; every other annotation
    and all widgets are removed.  Metadata, XMP and embedded files are cleared.

    ``widgets_removed_earlier`` counts widgets deleted while masking field
    boxes (and on raster pages that were replaced), so the report describes
    the whole run.  ``links_restored`` counts links re-inserted onto raster
    replacement pages; those are reported separately as
    ``raster_links_restored`` rather than as links preserved in place.
    """
    meta = doc.metadata or {}
    report: dict[str, Any] = {
        "metadata_removed": any(
            str(meta.get(key) or "").strip()
            for key in ("title", "author", "subject", "keywords", "creator", "producer")
        ),
        "xmp_removed": False,
        "attachments_removed": [],
        "annotations_removed": 0,
        "widgets_removed": widgets_removed_earlier,
        "links_preserved": 0,
    }

    try:
        xmp = doc.get_xml_metadata() or ""
    except Exception:  # noqa: BLE001 - malformed XMP must not abort masking
        xmp = ""
    if xmp.strip():
        doc.del_xml_metadata()
        report["xmp_removed"] = True
    doc.set_metadata({})

    for name in list(doc.embfile_names()):
        doc.embfile_del(name)
        report["attachments_removed"].append(name)

    total_links = 0
    for page in doc:
        total_links += len(page.get_links())
        for widget in list(page.widgets()):
            page.delete_widget(widget)
            report["widgets_removed"] += 1
        for annot in list(page.annots() or []):
            kind = annot.type[0]
            if kind == pymupdf.PDF_ANNOT_WIDGET:
                page.delete_annot(annot)
                report["widgets_removed"] += 1
            else:
                page.delete_annot(annot)
                report["annotations_removed"] += 1
    report["links_preserved"] = max(0, total_links - links_restored)

    # Deleting the last widget usually drops /AcroForm; clear any orphaned
    # field tree so values cannot be extracted from the catalog.
    if doc.xref_get_key(doc.pdf_catalog(), "AcroForm")[1] != "null":
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm", "null")
    return report


def document_leaks(doc: pymupdf.Document) -> list[str]:
    """Return share-time leakage still present in a masked output."""
    problems: list[str] = []
    meta = doc.metadata or {}
    for key in ("title", "author", "subject", "keywords", "creator", "producer"):
        if str(meta.get(key) or "").strip():
            problems.append(f"output metadata still contains {key}")
    try:
        xmp = doc.get_xml_metadata() or ""
    except Exception:  # noqa: BLE001 - malformed XMP is itself a problem
        xmp = "unreadable"
    if xmp.strip():
        problems.append("output XMP metadata remains")
    attachments = doc.embfile_names()
    if attachments:
        problems.append(f"output still embeds {len(attachments)} attachment(s)")
    annotations = 0
    widgets = 0
    for page in doc:
        widgets += len(list(page.widgets()))
        for annot in page.annots() or []:
            if annot.type[0] not in (
                pymupdf.PDF_ANNOT_LINK,
                pymupdf.PDF_ANNOT_WIDGET,
            ):
                annotations += 1
    if widgets:
        problems.append(f"output still has {widgets} form widget(s)")
    if annotations:
        problems.append(f"output still has {annotations} non-link annotation(s)")
    return problems


__all__ = ["document_leaks", "sanitize_document"]
