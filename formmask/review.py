"""Generate review.html from manifest and PDFs."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image


def _crop_pdf_page(pdf_path: Path, page_index: int, box: list[float], dpi: int = 200) -> bytes:
    doc = pymupdf.open(str(pdf_path))
    page = doc[page_index]
    # Increase the crop box slightly for context.
    x0, y0, x1, y1 = box
    pad = 8
    rect = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    clip = rect & page.rect
    pix = page.get_pixmap(clip=clip, dpi=dpi)
    bio = io.BytesIO()
    Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
    doc.close()
    return bio.getvalue()


def generate_review(out_dir: Path, input_dir: Path | None = None) -> Path:
    manifest_path = out_dir / "manifest.jsonl"
    records: list[dict[str, Any]] = []
    if manifest_path.exists():
        with open(manifest_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))

    rows: list[str] = []
    for rec in records:
        input_name = rec["input"]
        output_name = rec["output"]
        in_pdf = (input_dir or out_dir) / input_name
        out_pdf = out_dir / output_name
        if not in_pdf.exists():
            in_pdf = out_pdf
        fields = rec.get("fields", [])
        for fld in fields:
            page_index = fld.get("page", 1) - 1
            box = fld.get("box_target", fld.get("box_ref", []))
            if len(box) != 4:
                continue
            before = _crop_pdf_page(in_pdf, page_index, box, dpi=200)
            after = _crop_pdf_page(out_pdf, page_index, box, dpi=200)
            b64_before = base64.b64encode(before).decode("ascii")
            b64_after = base64.b64encode(after).decode("ascii")
            rows.append(
                f"""<tr data-field="{fld['name']}">
                <td><input type="checkbox" data-field="{fld['name']}"></td>
                <td>{input_name}</td>
                <td>{fld['name']}</td>
                <td><img src="data:image/png;base64,{b64_before}" alt="before"></td>
                <td><img src="data:image/png;base64,{b64_after}" alt="after"></td>
                <td><pre>{json.dumps(fld, indent=2)}</pre></td>
                </tr>"""
            )

    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>formmask review</title>
<style>
  body {{ font-family: sans-serif; margin: 20px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ccc; padding: 8px; vertical-align: top; }}
  img {{ max-width: 300px; }}
  pre {{ font-size: 10px; max-width: 300px; overflow: auto; }}
</style>
</head>
<body>
<h1>formmask review</h1>
<table>
<thead>
<tr><th>OK</th><th>Doc</th><th>Field</th><th>Before</th><th>After</th><th>Manifest</th></tr>
</thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
</body>
</html>"""

    path = out_dir / "review.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path
