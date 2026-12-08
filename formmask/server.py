"""FastAPI annotator web UI."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any

import pymupdf
import yaml
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

from formmask.config import save_config

app = FastAPI()

HTML = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>formmask annotator</title>
<style>
body { font-family: sans-serif; margin: 0; display: flex; height: 100vh; }
#left { flex: 1; overflow: auto; position: relative; touch-action: none; }
#right { width: 320px; border-left: 1px solid #ccc; padding: 10px; overflow: auto; }
#canvas { position: absolute; top: 0; left: 0; cursor: crosshair; }
#img { display: block; user-select: none; }
.row { margin-bottom: 6px; }
.row input, .row select { width: 100%; box-sizing: border-box; }
button { margin-top: 6px; }
</style>
</head>
<body>
<div id="left">
  <img id="img" src="" alt="page">
  <canvas id="canvas"></canvas>
</div>
<div id="right">
  <h3>formmask annotator</h3>
  <div class="row">
    <label>PDF</label>
    <select id="pdf"></select>
  </div>
  <div class="row">
    <label>Page</label>
    <input id="page" type="number" value="1" min="1">
  </div>
  <div class="row">
    <label>DPI</label>
    <input id="dpi" type="number" value="150" min="72" max="400">
  </div>
  <button id="load">Load</button>
  <hr>
  <p>Drag on the image to draw a field box.</p>
  <div id="fields"></div>
  <button id="add">Add field</button>
  <hr>
  <button id="export">Export YAML</button>
  <pre id="yaml"></pre>
</div>
<script>
const $ = id => document.getElementById(id);
let start = null, rectEl = null, currentBox = null;
let fields = [];

async function listPdfs() {
  const r = await fetch('/api/pdfs');
  const pdfs = await r.json();
  const sel = $('pdf');
  sel.innerHTML = '';
  pdfs.forEach(p => { const o = document.createElement('option'); o.value = p; o.textContent = p; sel.appendChild(o); });
}

function loadImage() {
  const pdf = $('pdf').value, page = $('page').value, dpi = $('dpi').value;
  $('img').src = `/api/page?pdf=${encodeURIComponent(pdf)}&page=${page}&dpi=${dpi}`;
}

$('load').onclick = loadImage;
$('img').onload = () => {
  const c = $('canvas');
  c.width = $('img').naturalWidth; c.height = $('img').naturalHeight;
  c.style.width = $('img').width + 'px'; c.style.height = $('img').height + 'px';
  drawRects();
};

function toDoc(x, y) {
  const img = $('img');
  return { x: x * 72 / $('dpi').value, y: y * 72 / $('dpi').value };
}

$('canvas').addEventListener('pointerdown', e => {
  const rect = $('canvas').getBoundingClientRect();
  start = { x: e.clientX - rect.left, y: e.clientY - rect.top };
  rectEl = document.createElement('div');
  rectEl.style.position = 'absolute';
  rectEl.style.border = '2px dashed red';
  rectEl.style.background = 'rgba(255,0,0,0.1)';
  $('left').appendChild(rectEl);
});
$('canvas').addEventListener('pointermove', e => {
  if (!start) return;
  const rect = $('canvas').getBoundingClientRect();
  const x = e.clientX - rect.left, y = e.clientY - rect.top;
  const l = Math.min(start.x, x), t = Math.min(start.y, y);
  rectEl.style.left = l + 'px'; rectEl.style.top = t + 'px';
  rectEl.style.width = Math.abs(x - start.x) + 'px'; rectEl.style.height = Math.abs(y - start.y) + 'px';
});
$('canvas').addEventListener('pointerup', e => {
  const rect = $('canvas').getBoundingClientRect();
  const x = e.clientX - rect.left, y = e.clientY - rect.top;
  const l = Math.min(start.x, x), t = Math.min(start.y, y);
  const r = Math.max(start.x, x), b = Math.max(start.y, y);
  const p0 = toDoc(l, t), p1 = toDoc(r, b);
  currentBox = [p0.x, p0.y, p1.x, p1.y];
  fields.push({ name: 'field' + (fields.length + 1), kind: 'text', generator: 'person_name', key: '', box: currentBox });
  renderFields();
  drawRects();
  start = null; rectEl = null;
});

function renderFields() {
  const c = $('fields'); c.innerHTML = '';
  fields.forEach((f, i) => {
    const d = document.createElement('div'); d.className = 'row';
    d.innerHTML = `<input value="${f.name}" onchange="fields[${i}].name=this.value">` +
      `<select onchange="fields[${i}].kind=this.value">` +
      `<option ${f.kind==='text'?'selected':''}>text</option>` +
      `<option ${f.kind==='blank'?'selected':''}>blank</option>` +
      `<option ${f.kind==='region'?'selected':''}>region</option>` +
      `<option ${f.kind==='overlay_image'?'selected':''}>overlay_image</option></select>` +
      `<input value="${f.generator}" onchange="fields[${i}].generator=this.value">` +
      `<input placeholder="key" value="${f.key||''}" onchange="fields[${i}].key=this.value">`;
    c.appendChild(d);
  });
}

function drawRects() {
  document.querySelectorAll('div[style*="border: 2px dashed red"]').forEach(e => e.remove());
  const img = $('img');
  fields.forEach(f => {
    const d = document.createElement('div');
    d.style.position = 'absolute';
    d.style.border = '2px dashed red';
    const dpi = $('dpi').value;
    d.style.left = (f.box[0] * dpi / 72) + 'px';
    d.style.top = (f.box[1] * dpi / 72) + 'px';
    d.style.width = ((f.box[2]-f.box[0]) * dpi / 72) + 'px';
    d.style.height = ((f.box[3]-f.box[1]) * dpi / 72) + 'px';
    $('left').appendChild(d);
  });
}

$('add').onclick = () => {
  fields.push({ name: 'field' + (fields.length + 1), kind: 'text', generator: 'person_name', key: '', box: [0,0,0,0] });
  renderFields();
};

$('export').onclick = async () => {
  const payload = {
    version: 1,
    name: 'annotated',
    reference: { pdf: $('pdf').value, page: parseInt($('page').value), dpi: parseInt($('dpi').value) },
    defaults: { search_radius: 60, min_anchor_score: 0.72, font_family: 'auto' },
    fields: fields.map(f => ({ name: f.name, page: parseInt($('page').value), kind: f.kind,
      box: f.box, generator: { type: f.generator, key: f.key || undefined } }))
  };
  const r = await fetch('/api/config', { method: 'POST', headers: {'content-type':'application/json'}, body: JSON.stringify(payload) });
  const txt = await r.text();
  $('yaml').textContent = txt;
};

listPdfs().then(loadImage);
</script>
</body>
</html>
"""


def _pdf_candidates(config_pdf: Path | None) -> list[str]:
    candidates: list[str] = []
    if config_pdf:
        d = config_pdf.parent
        if d.exists():
            for p in sorted(d.glob("*.pdf")):
                candidates.append(str(p.resolve()))
    samples = Path("samples")
    if samples.exists():
        for p in sorted(samples.rglob("*.pdf")):
            candidates.append(str(p.resolve()))
    # De-duplicate while preserving order.
    seen = set()
    out = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def create_app(config_path: Path | None = None) -> FastAPI:
    config_pdf: Path | None = None
    if config_path:
        try:
            import yaml as _yaml

            with open(config_path, "r", encoding="utf-8") as f:
                raw = _yaml.safe_load(f)
            config_pdf = Path(raw.get("reference", {}).get("pdf", "")).resolve()
        except Exception:
            config_pdf = None

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML

    @app.get("/api/pdfs")
    def pdfs() -> list[str]:
        return _pdf_candidates(config_pdf)

    @app.get("/api/page")
    def page(
        pdf: str = Query(...),
        page: int = Query(1),
        dpi: int = Query(150),
    ) -> Response:
        doc = pymupdf.open(pdf)
        p = doc[page - 1]
        pix = p.get_pixmap(dpi=dpi)
        bio = io.BytesIO()
        Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
        doc.close()
        return Response(content=bio.getvalue(), media_type="image/png")

    @app.post("/api/config")
    def export_config(raw: dict[str, Any]) -> str:
        # Write next to the reference PDF.
        pdf = raw.get("reference", {}).get("pdf", "")
        out = Path(pdf).parent / "annotated.yaml" if pdf else Path("annotated.yaml")
        save_config(out, raw)
        return f"saved {out}\n{yaml.safe_dump(raw, default_flow_style=False, sort_keys=False)}"

    return app
