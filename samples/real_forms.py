"""Build realistic filled form fixtures from pinned public-domain templates.

The blank PDFs in ``samples/templates`` are unmodified IRS/USCIS forms.  This
module fills their AcroForm widgets with deterministic fictional data, flattens
the widgets so values live in the text layer, and writes matching v2 configs to
``examples/real_forms``.  It also makes a skewed raster scan of the W-9 page for
registration/deskew coverage.

Run ``python samples/real_forms.py --write-configs`` after changing a form
spec.  ``samples/make_samples.py`` calls :func:`make_realistic_samples` to
regenerate only the PDFs; generated PDFs stay gitignored.
"""

from __future__ import annotations

import argparse
import io
import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
import yaml
from PIL import Image

SAMPLES = Path(__file__).resolve().parent
TEMPLATES = SAMPLES / "templates"
GENERATED = SAMPLES / "generated"
EXAMPLES = SAMPLES.parent / "examples" / "real_forms"

TEXT_PREPROCESS: dict[str, Any] = {
    "auto_rotate": False,
    "crop": "off",
    "deskew": "off",
}
SCAN_PREPROCESS: dict[str, Any] = {
    "auto_rotate": False,
    "crop": "off",
    "deskew": "straighten",
}


@dataclass(frozen=True)
class PageType:
    name: str
    reference_page: int
    text_any: tuple[str, ...]
    text_none: tuple[str, ...] = ()


@dataclass(frozen=True)
class Fill:
    key: str
    page: int
    widget: int | str
    value: str
    kind: str = "text"  # text | checkbox | combo


@dataclass(frozen=True)
class Field:
    name: str
    fills: tuple[str, ...]
    page_type: str
    kind: str
    generator: dict[str, Any]
    verify: bool = True


@dataclass(frozen=True)
class Scan:
    output: str
    page_type: str
    source_page: int = 1
    dpi: int = 200
    angle_deg: float = 0.0
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    noise_sigma: float = 0.0
    quality: int = 90


@dataclass(frozen=True)
class Variant:
    """Same form layout, different prefilled values."""

    suffix: str
    overrides: dict[str, str]


@dataclass(frozen=True)
class Form:
    key: str
    name: str
    template: str
    output: str
    page_types: tuple[PageType, ...]
    sequence: tuple[tuple[str, bool], ...]
    fills: tuple[Fill, ...]
    fields: tuple[Field, ...]
    preprocess: dict[str, Any] = field(default_factory=lambda: dict(TEXT_PREPROCESS))
    scans: tuple[Scan, ...] = ()
    variants: tuple[Variant, ...] = ()


W9 = Form(
    key="w9",
    name="w9-realistic",
    template="irs_fw9.pdf",
    output="w9_filled.pdf",
    page_types=(
        PageType("form", 1, ("Print or type",)),
        PageType(
            "instructions",
            2,
            ("Form W-9 (Rev. 3-2024)",),
            ("Print or type",),
        ),
    ),
    sequence=(("form", False), ("instructions", True)),
    fills=(
        Fill("name", 1, 0, "Xavier Blake"),
        Fill("business", 1, 1, "Northwind Analytics LLC"),
        Fill("llc_checkbox", 1, 7, "6", "checkbox"),
        Fill("llc_code", 1, 8, "P"),
        Fill("exempt_code", 1, 10, "1"),
        Fill("address", 1, 14, "4821 Cedar Ridge Road"),
        Fill("city_state_zip", 1, 15, "Portland, OR 97205"),
        Fill(
            "requester",
            1,
            17,
            "Acme Holdings, 900 Market Street, San Francisco, CA 94103",
        ),
        Fill("ssn_1", 1, 18, "987"),
        Fill("ssn_2", 1, 19, "65"),
        Fill("ssn_3", 1, 20, "4321"),
        Fill("ein_1", 1, 21, "45"),
        Fill("ein_2", 1, 22, "6789012"),
    ),
    fields=(
        Field(
            "holder_name",
            ("name",),
            "form",
            "text",
            {"type": "person_name", "key": "holder"},
        ),
        Field("business_name", ("business",), "form", "text", {"type": "company"}),
        Field(
            "street_address",
            ("address",),
            "form",
            "text",
            {"type": "constant", "value": "7735 Oak Place"},
        ),
        Field(
            "city_state_zip",
            ("city_state_zip",),
            "form",
            "text",
            {"type": "constant", "value": "Salem, OR 97301"},
        ),
        Field(
            "ssn",
            ("ssn_1", "ssn_2", "ssn_3"),
            "form",
            "text",
            {"type": "digits", "groups": [3, 2, 4], "separator": "-"},
        ),
        Field(
            "ein",
            ("ein_1", "ein_2"),
            "form",
            "text",
            {"type": "digits", "groups": [2, 7], "separator": "-"},
        ),
        Field("llc_checkbox", ("llc_checkbox",), "form", "region", {"type": "blank"}),
        Field(
            "llc_classification",
            ("llc_code",),
            "form",
            "text",
            {"type": "constant", "value": "S"},
        ),
    ),
    scans=(
        Scan(
            "w9_scan.pdf",
            "form",
            angle_deg=1.5,
            scale=0.995,
            dx=12.0,
            dy=9.0,
            noise_sigma=3.0,
        ),
        Scan(
            "w9_scale_down.pdf",
            "form",
            scale=0.97,
        ),
        Scan(
            "w9_scale_up.pdf",
            "form",
            scale=1.03,
        ),
        Scan(
            "w9_rotate.pdf",
            "form",
            angle_deg=2.5,
        ),
        Scan(
            "w9_noise.pdf",
            "form",
            noise_sigma=12.0,
        ),
        Scan(
            "w9_combo.pdf",
            "form",
            angle_deg=-2.0,
            scale=1.02,
            dx=-8.0,
            dy=5.0,
            noise_sigma=8.0,
        ),
    ),
    variants=(
        Variant(
            "alt",
            {
                "name": "Mara Ellison",
                "business": "Cedarline Consulting LLC",
                "llc_code": "C",
                "exempt_code": "2",
                "address": "77 Harbor View Lane",
                "city_state_zip": "Austin, TX 78701",
                "requester": "Bluewater Partners, 500 River Road, Denver, CO 80202",
                "ssn_1": "246",
                "ssn_2": "80",
                "ssn_3": "1357",
                "ein_1": "73",
                "ein_2": "2049185",
            },
        ),
    ),
)


W4 = Form(
    key="w4",
    name="w4-realistic",
    template="irs_fw4.pdf",
    output="w4_filled.pdf",
    page_types=(
        PageType("employee", 1, ("Employee’s Withholding Certificate",)),
        PageType("instructions", 2, ("General Instructions",)),
        PageType("multiple_jobs", 3, ("Step 2(b)—Multiple Jobs Worksheet",)),
        PageType("deductions", 4, ("Step 4(b)—Deductions Worksheet",)),
        PageType(
            "tables",
            5,
            ("Lower Paying Job Annual Taxable Wage & Salary",),
        ),
    ),
    sequence=(
        ("employee", False),
        ("instructions", False),
        ("multiple_jobs", False),
        ("deductions", False),
        ("tables", False),
    ),
    fills=(
        Fill("first", 1, 0, "Xavier"),
        Fill("last", 1, 1, "Blake"),
        Fill("address", 1, 2, "4821 Cedar Ridge Road"),
        Fill("city_state_zip", 1, 3, "Portland, OR 97205"),
        Fill("ssn", 1, 4, "987-65-4321"),
        Fill("filing_single", 1, 5, "On", "checkbox"),
        Fill("ded_1", 4, 0, "123456"),
        Fill("ded_2", 4, 1, "234567"),
        Fill("ded_3", 4, 2, "345678"),
        Fill("ded_4", 4, 3, "456789"),
    ),
    fields=(
        Field("first_name", ("first",), "employee", "text", {"type": "first_name"}),
        Field("last_name", ("last",), "employee", "text", {"type": "last_name"}),
        Field(
            "street_address",
            ("address",),
            "employee",
            "text",
            {"type": "constant", "value": "7735 Oak Place"},
        ),
        Field(
            "city_state_zip",
            ("city_state_zip",),
            "employee",
            "text",
            {"type": "constant", "value": "Salem, OR 97301"},
        ),
        Field(
            "ssn",
            ("ssn",),
            "employee",
            "text",
            {"type": "digits", "groups": [3, 2, 4], "separator": "-"},
        ),
        Field(
            "filing_status_single",
            ("filing_single",),
            "employee",
            "region",
            {"type": "blank"},
        ),
        Field(
            "deduction_1",
            ("ded_1",),
            "deductions",
            "text",
            {"type": "constant", "value": "64000"},
        ),
        Field(
            "deduction_2",
            ("ded_2",),
            "deductions",
            "text",
            {"type": "constant", "value": "1800"},
        ),
        Field(
            "deduction_3",
            ("ded_3",),
            "deductions",
            "text",
            {"type": "constant", "value": "250"},
        ),
        Field(
            "deduction_4",
            ("ded_4",),
            "deductions",
            "text",
            {"type": "constant", "value": "125"},
        ),
    ),
    variants=(
        Variant(
            "alt",
            {
                "first": "Mara",
                "last": "Ellison",
                "address": "77 Harbor View Lane",
                "city_state_zip": "Austin, TX 78701",
                "ssn": "246-80-1357",
                "ded_1": "654321",
                "ded_2": "765432",
                "ded_3": "876543",
                "ded_4": "987654",
            },
        ),
    ),
)


I9 = Form(
    key="i9",
    name="i9-realistic",
    template="uscis_i9.pdf",
    output="i9_filled.pdf",
    page_types=(
        PageType("employee", 1, ("Employment Eligibility Verification",)),
        PageType("lists", 2, ("LISTS OF ACCEPTABLE DOCUMENTS",)),
        PageType(
            "preparer",
            3,
            ("Supplement A",),
            ("Employment Eligibility Verification",),
        ),
        PageType(
            "reverification",
            4,
            ("Supplement B",),
            ("Employment Eligibility Verification",),
        ),
    ),
    sequence=(
        ("employee", False),
        ("lists", False),
        ("preparer", False),
        ("reverification", False),
    ),
    fills=(
        Fill("last", 1, "Last Name (Family Name)", "Blake"),
        Fill("first", 1, "First Name Given Name", "Xavier"),
        Fill("middle", 1, "Employee Middle Initial (if any)", "A"),
        Fill("other_last", 1, "Employee Other Last Names Used (if any)", "Hart"),
        Fill("address", 1, "Address Street Number and Name", "4821 Cedar Ridge Road"),
        Fill("apt", 1, "Apt Number (if any)", "4B"),
        Fill("city", 1, "City or Town", "Portland"),
        Fill("state", 1, "State", "OR", "combo"),
        Fill("zip", 1, "ZIP Code", "97205"),
        Fill("dob", 1, "Date of Birth mmddyyyy", "03/15/1985"),
        Fill("ssn", 1, "US Social Security Number", "987654321"),
        Fill("email", 1, "Employees E-mail Address", "xavier.blake@example.com"),
        Fill("phone", 1, "Telephone Number", "503-555-0147"),
        Fill("citizen", 1, "CB_1", "On", "checkbox"),
        Fill("signature", 1, "Signature of Employee", "Xavier Blake"),
        Fill("sign_date", 1, "Today's Date mmddyyy", "12/10/2026"),
        Fill(
            "employer_rep",
            1,
            "Last Name First Name and Title of Employer or Authorized Representative",
            "Quincy Hart, HR Manager",
        ),
        Fill("employer_sig", 1, "Signature of Employer or AR", "Quincy Hart"),
        Fill("employer_date", 1, "S2 Todays Date mmddyyyy", "12/11/2026"),
        Fill(
            "employer_org",
            1,
            "Employers Business or Org Name",
            "Northwind Analytics LLC",
        ),
        Fill(
            "employer_addr",
            1,
            "Employers Business or Org Address",
            "900 Market Street, San Francisco, CA 94103",
        ),
        Fill(
            "preparer_last",
            3,
            "Preparer or Translator Last Name (Family Name) 0",
            "Reed",
        ),
        Fill(
            "preparer_first",
            3,
            "Preparer or Translator First Name (Given Name) 0",
            "Sawyer",
        ),
        Fill("preparer_date", 3, "Sig Date mmddyyyy 0", "12/12/2026"),
        Fill("rehire_last", 4, "Last Name 0", "Blake"),
        Fill("rehire_first", 4, "First Name 0", "Xavier"),
        Fill("rehire_date", 4, "Date of Rehire 0", "01/05/2027"),
        Fill(
            "doc_title",
            4,
            "Document Title 0",
            "Employment Authorization Document",
        ),
        Fill("doc_number", 4, "Document Number 0", "EAD-123456"),
        Fill("doc_expiration", 4, "Expiration Date 0", "01/04/2030"),
        Fill("rehire_rep", 4, "Name of Emp or Auth Rep 0", "Quincy Hart"),
        Fill("rehire_sig", 4, "Signature of Emp Rep 0", "Quincy Hart"),
        Fill("rehire_rep_date", 4, "Todays Date 0", "12/11/2026"),
    ),
    fields=(
        Field(
            "employee_last_name",
            ("last",),
            "employee",
            "text",
            {"type": "last_name", "key": "employee"},
        ),
        Field(
            "employee_first_name",
            ("first",),
            "employee",
            "text",
            {"type": "first_name", "key": "employee"},
        ),
        Field(
            "employee_middle_initial",
            ("middle",),
            "employee",
            "text",
            {"type": "constant", "value": "B"},
        ),
        Field(
            "employee_other_last_names",
            ("other_last",),
            "employee",
            "text",
            {"type": "last_name"},
        ),
        Field(
            "employee_address",
            ("address",),
            "employee",
            "text",
            {"type": "constant", "value": "7735 Oak Place"},
        ),
        Field(
            "employee_apt",
            ("apt",),
            "employee",
            "text",
            {"type": "constant", "value": "7C"},
        ),
        Field(
            "employee_city",
            ("city",),
            "employee",
            "text",
            {"type": "constant", "value": "Salem"},
        ),
        Field(
            "employee_state",
            ("state",),
            "employee",
            "text",
            {"type": "pick", "choices": ["CA", "FL", "NY", "WA"]},
        ),
        Field(
            "employee_zip",
            ("zip",),
            "employee",
            "text",
            {"type": "digits", "groups": [5], "separator": ""},
        ),
        Field(
            "employee_dob",
            ("dob",),
            "employee",
            "text",
            {"type": "date", "format": "%m/%d/%Y"},
        ),
        Field(
            "employee_ssn",
            ("ssn",),
            "employee",
            "text",
            {"type": "digits", "groups": [9], "separator": ""},
        ),
        Field(
            "employee_email",
            ("email",),
            "employee",
            "text",
            {"type": "email", "key": "employee"},
        ),
        Field(
            "employee_phone",
            ("phone",),
            "employee",
            "text",
            {"type": "phone", "key": "employee"},
        ),
        Field(
            "citizenship_checkbox",
            ("citizen",),
            "employee",
            "region",
            {"type": "blank"},
        ),
        Field(
            "employee_signature",
            ("signature",),
            "employee",
            "region",
            {"type": "signature_scribble", "key": "employee"},
        ),
        Field(
            "employee_sign_date",
            ("sign_date",),
            "employee",
            "text",
            {"type": "constant", "value": "02/14/2027"},
        ),
        Field(
            "employer_representative",
            ("employer_rep",),
            "employee",
            "text",
            {
                "type": "template",
                "key": "employer_rep",
                "template": "{full_name}, HR Manager",
            },
        ),
        Field(
            "employer_signature",
            ("employer_sig",),
            "employee",
            "region",
            {"type": "signature_scribble", "key": "employer_rep"},
        ),
        Field(
            "employer_sign_date",
            ("employer_date",),
            "employee",
            "text",
            {"type": "constant", "value": "02/15/2027"},
        ),
        Field(
            "employer_organization",
            ("employer_org",),
            "employee",
            "text",
            {"type": "company"},
        ),
        Field(
            "employer_address",
            ("employer_addr",),
            "employee",
            "text",
            {"type": "constant", "value": "1200 Market Street, San Francisco, CA 94103"},
        ),
        Field(
            "preparer_last_name",
            ("preparer_last",),
            "preparer",
            "text",
            {"type": "last_name", "key": "preparer"},
        ),
        Field(
            "preparer_first_name",
            ("preparer_first",),
            "preparer",
            "text",
            {"type": "first_name", "key": "preparer"},
        ),
        Field(
            "preparer_date",
            ("preparer_date",),
            "preparer",
            "text",
            {"type": "constant", "value": "02/16/2027"},
        ),
        Field(
            "rehire_last_name",
            ("rehire_last",),
            "reverification",
            "text",
            {"type": "last_name", "key": "employee"},
        ),
        Field(
            "rehire_first_name",
            ("rehire_first",),
            "reverification",
            "text",
            {"type": "first_name", "key": "employee"},
        ),
        Field(
            "rehire_date",
            ("rehire_date",),
            "reverification",
            "text",
            {"type": "constant", "value": "03/01/2027"},
        ),
        Field(
            "document_title",
            ("doc_title",),
            "reverification",
            "text",
            {"type": "constant", "value": "Permanent Resident Card"},
        ),
        Field(
            "document_number",
            ("doc_number",),
            "reverification",
            "text",
            {"type": "digits", "groups": [3, 6], "separator": "-"},
        ),
        Field(
            "document_expiration",
            ("doc_expiration",),
            "reverification",
            "text",
            {"type": "constant", "value": "06/30/2031"},
        ),
        Field(
            "rehire_representative",
            ("rehire_rep",),
            "reverification",
            "text",
            {"type": "person_name", "key": "employer_rep"},
        ),
        Field(
            "rehire_signature",
            ("rehire_sig",),
            "reverification",
            "region",
            {"type": "signature_scribble", "key": "employer_rep"},
        ),
        Field(
            "rehire_rep_date",
            ("rehire_rep_date",),
            "reverification",
            "text",
            {"type": "constant", "value": "03/02/2027"},
        ),
    ),
    scans=(
        Scan(
            "i9_scan.pdf",
            "employee",
            angle_deg=1.0,
            scale=0.99,
            dx=8.0,
            dy=5.0,
            noise_sigma=4.0,
        ),
    ),
    variants=(
        Variant(
            "alt",
            {
                "last": "Ellison",
                "first": "Mara",
                "middle": "R",
                "other_last": "Vance",
                "address": "77 Harbor View Lane",
                "apt": "12A",
                "city": "Austin",
                "state": "TX",
                "zip": "78701",
                "dob": "07/22/1992",
                "ssn": "246801357",
                "email": "mara.ellison@example.com",
                "phone": "512-555-0198",
                "signature": "Mara Ellison",
                "sign_date": "12/12/2026",
                "employer_rep": "Dana Brooks, Office Manager",
                "employer_sig": "Dana Brooks",
                "employer_date": "12/13/2026",
                "employer_org": "Cedarline Consulting LLC",
                "employer_addr": "1 Congress Avenue, Austin, TX 78701",
                "preparer_last": "Vance",
                "preparer_first": "Nora",
                "preparer_date": "12/14/2026",
                "rehire_last": "Ellison",
                "rehire_first": "Mara",
                "rehire_date": "02/02/2027",
                "doc_title": "Foreign Passport",
                "doc_number": "P-99887766",
                "doc_expiration": "09/15/2032",
                "rehire_rep": "Dana Brooks",
                "rehire_sig": "Dana Brooks",
                "rehire_rep_date": "12/13/2026",
            },
        ),
    ),
)


FORMS = (W9, W4, I9)
FORM_BY_KEY = {form.key: form for form in FORMS}

_STRIP = re.compile(r"[^0-9a-z]+")


def _normalize(value: str) -> str:
    return _STRIP.sub("", value.casefold())


def _union(boxes: list[list[float]]) -> list[float]:
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def _pad_box(box: list[float], amount: float, page: pymupdf.Page) -> list[float]:
    padded = [box[0] - amount, box[1] - amount, box[2] + amount, box[3] + amount]
    padded[0] = max(0.0, padded[0])
    padded[1] = max(0.0, padded[1])
    padded[2] = min(float(page.rect.width), padded[2])
    padded[3] = min(float(page.rect.height), padded[3])
    return [round(value, 1) for value in padded]


def _inset_box(box: list[float], amount: float, page: pymupdf.Page) -> list[float]:
    return _pad_box(box, -amount, page)


def _select_widget(page: pymupdf.Page, selector: int | str) -> pymupdf.Widget:
    widgets = list(page.widgets())
    if isinstance(selector, int):
        if selector >= len(widgets):
            raise KeyError(f"widget index {selector} outside page (has {len(widgets)})")
        return widgets[selector]
    matches = [
        widget
        for widget in widgets
        if (widget.field_name or "").strip() == selector.strip()
    ]
    if len(matches) != 1:
        raise KeyError(
            f"widget name {selector!r} matched {len(matches)} widgets on the page"
        )
    return matches[0]


def _set_widget_value(widget: pymupdf.Widget, fill: Fill) -> None:
    if fill.kind == "checkbox":
        if widget.field_type != pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
            raise ValueError(f"{fill.key}: widget is not a checkbox")
        widget.field_value = fill.value
        widget.update()
        if str(widget.field_value) not in (fill.value, "Yes", "On"):
            raise ValueError(
                f"{fill.key}: checkbox value {widget.field_value!r} != {fill.value!r}"
            )
        return
    if fill.kind == "combo":
        if widget.field_type != pymupdf.PDF_WIDGET_TYPE_COMBOBOX:
            raise ValueError(f"{fill.key}: widget is not a combobox")
        widget.field_value = fill.value
        widget.update()
        if str(widget.field_value) != fill.value:
            raise ValueError(
                f"{fill.key}: combobox value {widget.field_value!r} != {fill.value!r}"
            )
        return
    widget.field_value = fill.value
    widget.update()
    if not str(widget.field_value or "").strip():
        raise ValueError(f"{fill.key}: text widget did not accept {fill.value!r}")


def _text_box(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    value: str,
) -> list[float] | None:
    """Return the tight union of spans that make up ``value`` inside ``rect``."""
    target = _normalize(value)
    if not target:
        return None
    search = pymupdf.Rect(rect.x0 + 0.25, rect.y0 + 0.25, rect.x1 - 0.25, rect.y1 - 0.25)
    matched: list[list[float]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                span_box = list(span["bbox"])
                if not pymupdf.Rect(span_box).intersects(search):
                    continue
                token = _normalize(str(span.get("text", "")))
                if token and token in target:
                    matched.append(span_box)
    if not matched:
        return None
    return _union(matched)


def _field_box(
    page: pymupdf.Page,
    field: Field,
    rect_by_fill: dict[str, pymupdf.Rect],
    fill_by_key: dict[str, Fill],
) -> list[float]:
    if field.kind == "text":
        parts: list[list[float]] = []
        for key in field.fills:
            fill = fill_by_key[key]
            box = _text_box(page, rect_by_fill[key], fill.value)
            if box is None:
                raise RuntimeError(
                    f"{field.name}: could not locate {fill.value!r} after flattening"
                )
            parts.append(box)
        return _pad_box(_union(parts), 0.3, page)

    rect = _union([list(rect_by_fill[key]) for key in field.fills])
    if field.generator.get("type") == "signature_scribble":
        # Extend slightly upward: flattened signature text sits just above the
        # widget rect, while the printed label stays outside this box.
        box = [rect[0], rect[1] - 0.75, rect[2], rect[3] - 0.25]
        return _pad_box(box, 0.2, page)
    return _inset_box(rect, 0.5, page)


def variant_fills(form: Form, suffix: str | None = None) -> tuple[Fill, ...]:
    """Return the fill set for the primary form or a named variant."""
    if suffix is None:
        return form.fills
    matches = [variant for variant in form.variants if variant.suffix == suffix]
    if not matches:
        raise KeyError(f"{form.key}: unknown variant {suffix!r}")
    overrides = matches[0].overrides
    return tuple(
        replace(fill, value=overrides.get(fill.key, fill.value))
        for fill in form.fills
    )


def variant_path(form: Form, suffix: str | None = None) -> Path:
    if suffix is None:
        return GENERATED / form.output
    return GENERATED / f"{Path(form.output).stem}_{suffix}.pdf"


def scan_path(scan: Scan) -> Path:
    return GENERATED / scan.output


def _fill_and_flatten(
    form: Form,
    fills: tuple[Fill, ...],
) -> tuple[pymupdf.Document, dict[str, list[float]]]:
    template = TEMPLATES / form.template
    if not template.exists():
        raise FileNotFoundError(
            f"missing template {template}; run python samples/fetch_templates.py"
        )
    doc = pymupdf.open(template)
    fill_by_key = {fill.key: fill for fill in fills}
    rect_by_fill: dict[str, pymupdf.Rect] = {}
    for fill in fills:
        page = doc[fill.page - 1]
        widget = _select_widget(page, fill.widget)
        _set_widget_value(widget, fill)
        rect_by_fill[fill.key] = pymupdf.Rect(widget.rect)

    doc.bake()
    boxes: dict[str, list[float]] = {}
    for spec in form.fields:
        page_number = fill_by_key[spec.fills[0]].page
        boxes[spec.name] = _field_box(
            doc[page_number - 1],
            spec,
            rect_by_fill,
            fill_by_key,
        )
    return doc, boxes


def _save_pdf(doc: pymupdf.Document, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path, deflate=True, garbage=3)
    doc.close()


def _make_scan(source_path: Path, destination: Path, scan: Scan) -> None:
    source = pymupdf.open(source_path)
    page = source[scan.source_page - 1]
    pix = page.get_pixmap(dpi=scan.dpi, alpha=False)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width, pix.n
    )
    if image.shape[2] == 4:
        image = image[:, :, :3]
    height, width = image.shape[:2]

    if scan.angle_deg or scan.scale != 1.0 or scan.dx or scan.dy:
        angle = math.radians(scan.angle_deg)
        cosine, sine = math.cos(angle), math.sin(angle)
        center_x, center_y = width / 2, height / 2
        matrix = np.array(
            [
                [
                    scan.scale * cosine,
                    -scan.scale * sine,
                    center_x
                    - scan.scale * (center_x * cosine - center_y * sine)
                    + scan.dx,
                ],
                [
                    scan.scale * sine,
                    scan.scale * cosine,
                    center_y
                    - scan.scale * (center_x * sine + center_y * cosine)
                    + scan.dy,
                ],
            ],
            dtype=np.float32,
        )
        warped = cv2.warpAffine(
            image,
            matrix,
            (width, height),
            flags=cv2.INTER_LINEAR,
            borderValue=(255, 255, 255),
        )
    else:
        warped = image.copy()

    if scan.noise_sigma:
        rng = np.random.default_rng(20260101)
        noise = rng.normal(0, scan.noise_sigma, warped.shape).astype(np.int16)
        warped = np.clip(warped.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    stream = io.BytesIO()
    Image.fromarray(warped).save(
        stream,
        format="JPEG",
        quality=scan.quality,
        optimize=True,
    )
    output = pymupdf.open()
    new_page = output.new_page(width=page.rect.width, height=page.rect.height)
    new_page.insert_image(new_page.rect, stream=stream.getvalue())
    output.save(destination, deflate=True, garbage=3)
    output.close()
    source.close()


def _config_dict(
    *,
    name: str,
    reference_pdf: str,
    page_types: tuple[PageType, ...],
    sequence: tuple[tuple[str, bool], ...],
    preprocess: dict[str, Any],
    fields: tuple[Field, ...],
    boxes: dict[str, list[float]],
    layout_fallback: bool,
) -> dict[str, Any]:
    rules: list[dict[str, Any]] = []
    for page_type in page_types:
        rule: dict[str, Any] = {
            "page_type": page_type.name,
            "text_any": list(page_type.text_any),
        }
        if page_type.text_none:
            rule["text_none"] = list(page_type.text_none)
        rules.append(rule)
    sequence_rows = []
    for page_type, repeat in sequence:
        row: dict[str, Any] = {"page_type": page_type}
        if repeat:
            row["repeat"] = True
        sequence_rows.append(row)
    return {
        "version": 2,
        "name": name,
        "reference": {
            "pdf": reference_pdf,
            "dpi": 150,
            "pages": {item.name: item.reference_page for item in page_types},
        },
        "recognition": {
            "ocr": "never",
            "rules": rules,
            "sequence": sequence_rows,
            "layout_fallback": layout_fallback,
            "min_confidence": 0.6,
        },
        "preprocess": dict(preprocess),
        "fields": [
            {
                "name": spec.name,
                "page_type": spec.page_type,
                "kind": spec.kind,
                "box": list(boxes[spec.name]),
                "generator": dict(spec.generator),
                "verify": spec.verify,
            }
            for spec in fields
        ],
    }


def _write_config(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Generated by samples/real_forms.py --write-configs.\n"
        "# Regenerate the filled PDFs with `python samples/make_samples.py`.\n"
    )
    path.write_text(
        header + yaml.safe_dump(
            data,
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def _write_form_config(form: Form, boxes: dict[str, list[float]]) -> None:
    data = _config_dict(
        name=form.name,
        reference_pdf=f"samples/generated/{form.output}",
        page_types=form.page_types,
        sequence=form.sequence,
        preprocess=form.preprocess,
        fields=form.fields,
        boxes=boxes,
        layout_fallback=True,
    )
    _write_config(EXAMPLES / f"{form.key}.yaml", data)


def _write_scan_config(form: Form, boxes: dict[str, list[float]]) -> None:
    if not form.scans:
        return
    scan = form.scans[0]
    page_type = next(item for item in form.page_types if item.name == scan.page_type)
    fields = tuple(spec for spec in form.fields if spec.page_type == scan.page_type)
    data = _config_dict(
        name=f"{form.name}-scan",
        reference_pdf=f"samples/generated/{form.output}",
        page_types=(page_type,),
        sequence=((scan.page_type, False),),
        preprocess=SCAN_PREPROCESS,
        fields=fields,
        boxes=boxes,
        layout_fallback=False,
    )
    _write_config(EXAMPLES / f"{form.key}_scan.yaml", data)


def make_realistic_samples(*, write_configs: bool = False) -> list[Path]:
    missing = [
        form.template
        for form in FORMS
        if not (TEMPLATES / form.template).exists()
    ]
    if missing:
        raise FileNotFoundError(
            "missing templates: "
            + ", ".join(missing)
            + "; run python samples/fetch_templates.py"
        )

    outputs: list[Path] = []
    for form in FORMS:
        boxes_by_variant: dict[str, dict[str, list[float]]] = {}
        doc, boxes = _fill_and_flatten(form, form.fills)
        output = variant_path(form)
        _save_pdf(doc, output)
        outputs.append(output)
        boxes_by_variant[""] = boxes

        for variant in form.variants:
            variant_doc, variant_boxes = _fill_and_flatten(
                form,
                variant_fills(form, variant.suffix),
            )
            variant_pdf = variant_path(form, variant.suffix)
            _save_pdf(variant_doc, variant_pdf)
            outputs.append(variant_pdf)
            boxes_by_variant[variant.suffix] = variant_boxes

        if write_configs:
            # One config must cover every prefilled variant of the same form.
            union_boxes = {
                spec.name: _union(
                    [boxes_by_variant[suffix][spec.name] for suffix in boxes_by_variant]
                )
                for spec in form.fields
            }
            _write_form_config(form, union_boxes)
            if form.scans:
                _write_scan_config(form, union_boxes)

        for scan in form.scans:
            destination = scan_path(scan)
            _make_scan(output, destination, scan)
            outputs.append(destination)
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-configs",
        action="store_true",
        help="rewrite examples/real_forms/*.yaml from the form specs",
    )
    args = parser.parse_args(argv)
    outputs = make_realistic_samples(write_configs=args.write_configs)
    for path in outputs:
        print(path.relative_to(SAMPLES.parent))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
