"""Masked output strips share-time leaks and keeps links/page labels."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import yaml

from fauxform_cli import main as cli_main
from fauxform_masking import MaskedDocument, verify_document


def _config(tmp_path: Path, pdf: Path, name: str) -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": name,
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "recognition": {"ocr": "never"},
                "preprocess": {"auto_rotate": False, "crop": "off", "deskew": "off"},
                "fields": [
                    {
                        "name": "account",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [135, 80, 305, 115],
                        "generator": {
                            "type": "digits",
                            "groups": [4, 4, 4, 4],
                            "separator": " ",
                        },
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _run(config: Path, pdf: Path, out: Path) -> dict:
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(config),
                "--input",
                str(pdf),
                "--out",
                str(out),
                "--seed",
                "3",
            ]
        )
        == 0
    )
    return json.loads((out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])


def _add_link(page: pymupdf.Page, uri: str, box: tuple[float, float, float, float]) -> None:
    page.insert_link(
        {
            "kind": pymupdf.LINK_URI,
            "from": pymupdf.Rect(*box),
            "uri": uri,
        }
    )


def _leaky_text_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((70, 100), "Account:", fontsize=12)
    doc.set_metadata({"title": "SECRET TITLE", "author": "Alice", "producer": "Acme"})
    doc.set_xml_metadata(
        "<x:xmpmeta xmlns:x='adobe:ns:meta/'>"
        "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'/>"
        "</x:xmpmeta>"
    )
    doc.embfile_add("secret.txt", b"hidden", filename="secret.txt")
    page.add_text_annot((300, 300), "private note")
    _add_link(page, "https://example.com/keep", (300, 320, 380, 340))

    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "account"
    widget.field_value = "ACCOUNT 1234"
    widget.rect = pymupdf.Rect(140, 85, 320, 110)
    widget.text_fontsize = 12
    page.add_widget(widget)

    outside = pymupdf.Widget()
    outside.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    outside.field_name = "unrelated"
    outside.field_value = "OUTSIDE 9999"
    outside.rect = pymupdf.Rect(400, 700, 520, 730)
    outside.text_fontsize = 12
    page.add_widget(outside)

    doc.save(str(path))
    doc.close()


def _image_only_pdf(path: Path) -> None:
    source = pymupdf.open()
    page = source.new_page(width=612, height=792)
    page.insert_text((140, 100), "ACCOUNT 1234", fontsize=12)
    pix = page.get_pixmap(dpi=150)

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(pymupdf.Rect(0, 0, 612, 792), pixmap=pix)
    _add_link(page, "https://example.com/raster", (140, 80, 300, 110))
    doc.set_page_labels(
        [{"startpage": 0, "prefix": "A-", "style": "", "firstpagenum": 1}]
    )
    doc.save(str(path))
    doc.close()
    source.close()


def test_text_output_strips_metadata_attachments_and_notes(
    tmp_path: Path,
) -> None:
    pdf = tmp_path / "leaky.pdf"
    _leaky_text_pdf(pdf)
    config = _config(tmp_path, pdf, "leaky")
    out = tmp_path / "out"
    record = _run(config, pdf, out)

    doc = pymupdf.open(str(out / "leaky.masked.pdf"))
    try:
        metadata = {key: value for key, value in doc.metadata.items() if value}
        assert set(metadata) <= {"format", "encryption"}
        assert not doc.get_xml_metadata()
        assert doc.embfile_names() == []
        assert list(doc[0].annots() or []) == []
        assert list(doc[0].widgets()) == []
        links = doc[0].get_links()
        assert [link.get("uri") for link in links] == ["https://example.com/keep"]
    finally:
        doc.close()

    sanitize = record["sanitize"]
    assert sanitize["metadata_removed"] is True
    assert sanitize["xmp_removed"] is True
    assert sanitize["attachments_removed"] == ["secret.txt"]
    assert sanitize["annotations_removed"] == 1
    assert sanitize["widgets_removed"] == 2  # one in the field box, one outside
    assert sanitize["links_preserved"] == 1
    assert record["verify"]["ok"] is True


def test_raster_replacement_keeps_links_and_page_labels(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _image_only_pdf(pdf)
    config = _config(tmp_path, pdf, "scan")
    out = tmp_path / "out"
    record = _run(config, pdf, out)

    doc = pymupdf.open(str(out / "scan.masked.pdf"))
    try:
        links = doc[0].get_links()
        assert [link.get("uri") for link in links] == ["https://example.com/raster"]
        assert doc.get_page_labels() == [
            {"startpage": 0, "prefix": "A-", "firstpagenum": 1}
        ]
        assert doc[0].get_label() == "A-"
    finally:
        doc.close()

    # The restored link is reported as a raster restore, not as an in-place
    # preserved link, so the two counters never overlap.
    assert record["sanitize"]["links_preserved"] == 0
    assert record["sanitize"]["raster_links_restored"] == 1
    assert record["verify"]["ok"] is True


def test_verification_flags_a_leaky_output(tmp_path: Path) -> None:
    pdf = tmp_path / "leaky.pdf"
    _leaky_text_pdf(pdf)

    report = verify_document(pdf, pdf, MaskedDocument(), 1)
    assert report.ok is False
    joined = " ".join(report.errors)
    assert "metadata" in joined
    assert "XMP" in joined
    assert "attachment" in joined
    assert "annotation" in joined
