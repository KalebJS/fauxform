"""Generate review.html from manifest and PDFs."""

from __future__ import annotations

import base64
import html
import io
import json
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from formmask_core.manifest import read_manifest


def _esc(value: Any) -> str:
    """Escape text that originates in input names, configs or manifests."""
    return html.escape(str(value), quote=False)


def _attr(value: Any) -> str:
    """Escape a value used inside an HTML attribute."""
    return html.escape(str(value), quote=True)


def _crop_pdf_page(
    pdf_path: Path, page_index: int, box: list[float], dpi: int = 200
) -> bytes | None:
    doc = pymupdf.open(str(pdf_path))
    try:
        if page_index < 0 or page_index >= doc.page_count:
            return None
        page = doc[page_index]
        # Increase the crop box slightly for context.
        x0, y0, x1, y1 = box
        pad = 8
        rect = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        clip = rect & page.rect
        pix = page.get_pixmap(clip=clip, dpi=dpi)
        bio = io.BytesIO()
        Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(
            bio, format="PNG"
        )
        return bio.getvalue()
    finally:
        doc.close()


def generate_review(out_dir: Path, input_dir: Path | None = None) -> Path:
    manifest_path = out_dir / "manifest.jsonl"
    if not manifest_path.exists():
        raise FileNotFoundError(f"manifest not found: {manifest_path}")
    records = read_manifest(manifest_path)

    rows: list[str] = []
    skipped: list[str] = []
    for rec in records:
        input_name = rec["input"]
        output_name = rec["output"]
        # API runs keep before-crops in the original input file, which often
        # lives outside the output root. Prefer the manifest's absolute
        # input_path; fall back to the historical out-dir lookup.
        in_pdf = (input_dir or out_dir) / input_name
        recorded_input = rec.get("input_path")
        if recorded_input:
            candidate = Path(str(recorded_input))
            if not candidate.is_absolute():
                candidate = out_dir / candidate
            if candidate.exists():
                in_pdf = candidate
        out_pdf = Path(output_name)
        if not out_pdf.is_absolute():
            out_pdf = out_dir / out_pdf
        input_is_output = not in_pdf.exists()
        if input_is_output:
            in_pdf = out_pdf
        fields = rec.get("fields") or []
        if not isinstance(fields, list):
            skipped.append(
                f"{input_name}: manifest fields must be a list, "
                f"got {type(fields).__name__}"
            )
            continue
        for fld in fields:
            if not isinstance(fld, dict):
                skipped.append(
                    f"{input_name}: field entries must be mappings, "
                    f"got {type(fld).__name__}"
                )
                continue
            try:
                page_number = int(fld.get("page", 1))
            except (TypeError, ValueError):
                skipped.append(
                    f"{fld.get('name', '?')}: invalid field page {fld.get('page')!r}"
                )
                continue
            page_index = page_number - 1
            if page_index < 0:
                skipped.append(
                    f"{fld.get('name', '?')}: field page {page_number} is out of range"
                )
                continue
            box_target = fld.get("box_target", fld.get("box_ref", []))
            box_source = fld.get("box_source", box_target)
            if not isinstance(box_target, (list, tuple)) or len(box_target) != 4:
                continue
            if not isinstance(box_source, (list, tuple)) or len(box_source) != 4 or input_is_output:
                box_source = box_target
            before = _crop_pdf_page(in_pdf, page_index, box_source, dpi=200)
            after = _crop_pdf_page(out_pdf, page_index, box_target, dpi=200)
            if before is None or after is None:
                skipped.append(
                    f"{fld.get('name', '?')}: page {page_number} is outside the "
                    "PDF page range"
                )
                continue
            b64_before = base64.b64encode(before).decode("ascii")
            b64_after = base64.b64encode(after).decode("ascii")
            display_fld = dict(fld)
            if display_fld.get("anchor_score") is None:
                display_fld["anchor_score"] = "—"
            gen_type = display_fld.get("generator", "")
            source = display_fld.get("source") or "manual"
            style = display_fld.get("redaction_style") or "erase"
            rows.append(
                f"""<tr data-field="{_attr(fld['name'])}">
                <td><input type="checkbox" data-field="{_attr(fld['name'])}"></td>
                <td>{_esc(input_name)}</td>
                <td>{_esc(fld['name'])} · {_esc(gen_type)} · {_esc(source)}/{_esc(style)}</td>
                <td><img class="crop" src="data:image/png;base64,{b64_before}" alt="before"></td>
                <td><img class="crop" src="data:image/png;base64,{b64_after}" alt="after"></td>
                <td><details><summary>manifest</summary><pre>{_esc(json.dumps(display_fld, indent=2, ensure_ascii=False))}</pre></details></td>
                </tr>"""
            )

    skipped_html = ""
    if skipped:
        items = "".join(f"<li>{_esc(message)}</li>" for message in skipped)
        skipped_html = (
            f'<div id="skipped"><strong>Skipped {len(skipped)} field(s) with '
            f"invalid page bounds:</strong><ul>{items}</ul></div>"
        )

    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>formmask review</title>
<style>
  body {{ font-family: sans-serif; margin: 20px; }}
  #controls {{ margin-bottom: 10px; }}
  table {{ border-collapse: collapse; width: 100%; table-layout: fixed; }}
  th, td {{ border: 1px solid #ccc; padding: 8px; vertical-align: top; overflow-wrap: anywhere; }}
  thead th {{ position: sticky; top: 0; background: #fff; z-index: 1; }}
  .crop {{ max-height: 110px; max-width: 100%; width: auto; display: block; }}
  pre {{ font-size: 10px; max-width: 100%; overflow: auto; }}
  .col-ok {{ width: 50px; }}
  .col-doc {{ width: 120px; }}
  .col-field {{ width: 140px; }}
  .col-before {{ width: 33%; }}
  .col-after {{ width: 33%; }}
  .col-manifest {{ width: auto; }}
  th:nth-child(3) {{ width: 140px; }}
  #skipped {{ margin: 10px 0; padding: 8px 12px; border: 1px solid #c62828;
             background: #ffebee; color: #8e0000; }}
</style>
</head>
<body>
<h1>formmask review</h1>
<div id="controls">
  <label><input type="checkbox" id="hideTicked"> hide ticked</label>
  <span id="counter"></span>
</div>
{skipped_html}
<table>
<colgroup>
  <col class="col-ok">
  <col class="col-doc">
  <col class="col-field">
  <col class="col-before">
  <col class="col-after">
  <col class="col-manifest">
</colgroup>
<thead>
<tr><th>OK</th><th>Doc</th><th>Field</th><th>Before</th><th>After</th><th>Manifest</th></tr>
</thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
<script>
const rows = document.querySelectorAll('tbody tr');
const hideTicked = document.getElementById('hideTicked');
const counter = document.getElementById('counter');
function update() {{
  let reviewed = 0;
  rows.forEach(r => {{
    const cb = r.querySelector('input[type="checkbox"]');
    if (cb.checked) reviewed++;
    r.style.display = hideTicked.checked && cb.checked ? 'none' : '';
  }});
  counter.textContent = reviewed + ' / ' + rows.length + ' reviewed';
}}
hideTicked.addEventListener('change', update);
rows.forEach(r => r.querySelector('input[type="checkbox"]').addEventListener('change', update));
update();
</script>
</body>
</html>"""

    path = out_dir / "review.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path
