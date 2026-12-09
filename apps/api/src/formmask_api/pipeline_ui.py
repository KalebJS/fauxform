"""Inline multi-page pipeline inspector served at ``/pipeline``.

No build step, CDN or static directory: the page talks only to the local
``/api/*`` routes.
"""

from __future__ import annotations

HTML = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>formmask pipeline inspector</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; font-family: sans-serif; color: #1f2937; background: #f3f5f7; }
button, input, select { font-family: inherit; }
header { display: flex; align-items: center; gap: 14px; padding: 10px 16px; background: #fff; border-bottom: 1px solid #d9dee5; position: sticky; top: 0; z-index: 20; }
.brand { font-weight: 700; font-size: 16px; white-space: nowrap; }
.brand span { font-weight: 400; color: #6b7280; font-size: 12px; margin-left: 6px; }
.configline { flex: 1; min-width: 0; font-size: 12px; color: #4b5563; display: flex; gap: 10px; flex-wrap: wrap; }
.configline code { font-size: 11px; color: #374151; overflow-wrap: anywhere; }
.link { color: #1565c0; text-decoration: none; font-size: 12px; white-space: nowrap; }
.link:hover { text-decoration: underline; }
.controls { display: grid; grid-template-columns: minmax(240px, 2fr) minmax(180px, 1.4fr) 80px auto auto; gap: 10px; align-items: end; padding: 12px 16px; background: #fff; border-bottom: 1px solid #e5e7eb; }
.controls label { display: flex; flex-direction: column; gap: 4px; font-size: 11px; color: #6b7280; text-transform: uppercase; letter-spacing: .04em; }
.controls input, .controls select { width: 100%; padding: 7px 8px; border: 1px solid #cbd5e1; border-radius: 5px; font-size: 13px; background: #fff; color: #111827; }
.controls button { padding: 8px 12px; border-radius: 5px; border: 1px solid #cbd5e1; background: #fff; cursor: pointer; font-size: 13px; }
.controls button.primary { background: #1565c0; border-color: #1565c0; color: #fff; }
.controls button:disabled { opacity: .5; cursor: default; }
.status { font-size: 12px; padding: 4px 9px; border-radius: 10px; background: #e5e7eb; color: #374151; align-self: center; white-space: nowrap; }
.status.ok { background: #c8e6c9; color: #1b5e20; }
.status.running { background: #bbdefb; color: #0d47a1; }
.status.error { background: #ffcdd2; color: #b71c1c; }
.templatebar { padding: 8px 16px; background: #fbfcfd; border-bottom: 1px solid #e5e7eb; font-size: 12px; color: #4b5563; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.chip { display: inline-block; padding: 3px 8px; border-radius: 11px; background: #e8eef7; color: #1e3a5f; font-size: 11px; }
main { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 14px; padding: 14px 16px 24px; align-items: start; }
.sidebar { background: #fff; border: 1px solid #dfe4ea; border-radius: 7px; overflow: hidden; position: sticky; top: 84px; max-height: calc(100vh - 100px); overflow-y: auto; }
.sidebar h2 { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: #6b7280; margin: 0; padding: 10px 12px 6px; }
.doclist, .pagelist { padding: 0 8px 8px; display: flex; flex-direction: column; gap: 4px; }
.docitem, .pageitem { text-align: left; border: 1px solid transparent; background: #f8fafc; border-radius: 5px; padding: 7px 8px; cursor: pointer; color: #1f2937; font-size: 12px; }
.docitem:hover, .pageitem:hover { background: #eef4fb; }
.docitem.active, .pageitem.active { border-color: #1565c0; background: #e8f1fb; }
.docitem b { display: block; font-size: 12px; overflow-wrap: anywhere; }
.docitem span { color: #6b7280; font-size: 11px; }
.pageitem { display: grid; grid-template-columns: 28px 1fr auto; gap: 6px; align-items: center; }
.pnum { font-weight: 700; color: #1565c0; }
.ptype { overflow-wrap: anywhere; }
.pfields { grid-column: 2 / 4; color: #6b7280; font-size: 11px; }
.detail { min-width: 0; }
.empty { background: #fff; border: 1px dashed #cbd5e1; border-radius: 7px; padding: 32px; text-align: center; color: #6b7280; font-size: 14px; }
.pagehead { display: flex; justify-content: space-between; gap: 14px; align-items: start; margin-bottom: 10px; }
.pagehead h2 { margin: 0; font-size: 20px; }
.pagesub { color: #6b7280; font-size: 12px; margin-top: 3px; overflow-wrap: anywhere; }
.badges { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.badge { display: inline-block; padding: 3px 8px; border-radius: 10px; font-size: 11px; background: #e5e7eb; color: #374151; }
.badge.masked, .badge.ok { background: #c8e6c9; color: #1b5e20; }
.badge.unrecognized, .badge.error, .badge.old-text-remains { background: #ffcdd2; color: #b71c1c; }
.badge.no-fields, .badge.no-located-fields, .badge.not-masked { background: #fff59d; color: #6d4c00; }
.metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; margin-bottom: 12px; }
.metric { background: #fff; border: 1px solid #dfe4ea; border-radius: 6px; padding: 8px 10px; min-width: 0; }
.metric .label { display: block; font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: #6b7280; margin-bottom: 3px; }
.metric .value { font-size: 12px; overflow-wrap: anywhere; }
.warnings { background: #fff8e1; border: 1px solid #f0d58a; border-radius: 6px; padding: 8px 10px; margin-bottom: 12px; font-size: 12px; }
.warnings b { display: block; margin-bottom: 4px; }
.viewerbar { display: flex; gap: 14px; align-items: center; font-size: 12px; color: #4b5563; margin-bottom: 6px; }
.viewerbar label { display: flex; align-items: center; gap: 4px; }
.hint { color: #6b7280; }
.viewer { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: start; }
.viewer figure { margin: 0; background: #fff; border: 1px solid #dfe4ea; border-radius: 6px; overflow: hidden; }
.viewer figcaption { padding: 6px 10px; font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: #6b7280; border-bottom: 1px solid #eef1f4; }
.pagewrap { position: relative; background: #f8fafc; min-height: 120px; }
.pagewrap img { display: block; width: 100%; height: auto; }
.pagewrap canvas { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
h3 { font-size: 13px; margin: 16px 0 8px; }
table { width: 100%; border-collapse: collapse; background: #fff; font-size: 11px; border: 1px solid #dfe4ea; }
th, td { border-bottom: 1px solid #eef1f4; padding: 6px 7px; text-align: left; vertical-align: top; }
th { background: #f8fafc; color: #6b7280; font-weight: 600; text-transform: uppercase; font-size: 10px; letter-spacing: .04em; }
tbody tr { cursor: pointer; }
tbody tr:hover { background: #f4f8fd; }
tbody tr.highlight { background: #e8f1fb; }
td.mono { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
.status-text { font-weight: 600; }
.status-text.replaced, .status-text.replaced-signature { color: #2e7d32; }
.status-text.erased { color: #1565c0; }
.status-text.replaced-raster, .status-text.erased-raster { color: #ef6c00; }
.status-text.overlay { color: #6a1b9a; }
.status-text.verify-failed { color: #c62828; }
details { margin-top: 12px; background: #fff; border: 1px solid #dfe4ea; border-radius: 6px; padding: 8px 10px; }
summary { cursor: pointer; font-size: 12px; color: #4b5563; }
pre { margin: 8px 0 0; font-size: 11px; overflow: auto; max-height: 420px; }
#toastarea { position: fixed; right: 12px; top: 12px; z-index: 100; display: flex; flex-direction: column; gap: 6px; }
.toast { background: #111827; color: #fff; padding: 8px 12px; border-radius: 5px; font-size: 12px; max-width: 360px; box-shadow: 0 4px 12px rgba(0,0,0,.2); }
@media (max-width: 900px) {
  main { grid-template-columns: 1fr; }
  .sidebar { position: static; max-height: none; }
  .viewer { grid-template-columns: 1fr; }
  .controls { grid-template-columns: 1fr 1fr; }
}
</style>
</head>
<body>
<header>
  <div class="brand">formmask<span>pipeline inspector</span></div>
  <div class="configline"><code id="configname">config: —</code><code id="configpath"></code></div>
  <a class="link" href="/">Workbench</a>
</header>

<section class="controls">
  <label>Input PDF<select id="inputselect"></select></label>
  <label>Output directory<input id="outdir" type="text" value="./out"></label>
  <label>Seed<input id="seed" type="number" value="1"></label>
  <button id="runbtn" class="primary">Run pipeline</button>
  <button id="loadbtn">Load run</button>
  <span id="status" class="status">idle</span>
</section>
<div id="templatebar" class="templatebar"><span class="hint">No page templates loaded.</span></div>

<main>
  <aside class="sidebar">
    <h2>Documents</h2>
    <div id="doclist" class="doclist"></div>
    <h2>Pages</h2>
    <div id="pagelist" class="pagelist"></div>
  </aside>
  <section class="detail" id="detail">
    <div id="empty" class="empty">Run a document or load an output directory to inspect page routing, registration, masks and verification.</div>
    <div id="pageview" hidden>
      <div class="pagehead">
        <div>
          <h2 id="pagetitle">Page</h2>
          <div id="pagesub" class="pagesub"></div>
        </div>
        <div id="pagebadges" class="badges"></div>
      </div>
      <div id="metrics" class="metrics"></div>
      <div id="warnings"></div>
      <div class="viewerbar">
        <label><input type="checkbox" id="showlabels" checked> field labels</label>
        <span class="hint">Click a field row to highlight its box. Before boxes are hidden for straightened scans.</span>
      </div>
      <div class="viewer">
        <figure>
          <figcaption>Before</figcaption>
          <div class="pagewrap"><img id="beforeimg" alt="before page"><canvas id="beforecanvas"></canvas></div>
        </figure>
        <figure>
          <figcaption>After</figcaption>
          <div class="pagewrap"><img id="afterimg" alt="after page"><canvas id="aftercanvas"></canvas></div>
        </figure>
      </div>
      <h3>Fields</h3>
      <table id="fieldtable"></table>
      <details><summary>Page manifest</summary><pre id="rawjson"></pre></details>
    </div>
  </section>
</main>
<div id="toastarea"></div>

<script>
const $ = id => document.getElementById(id);
const state = {
  config: null,
  pdfs: [],
  records: [],
  docIndex: 0,
  pageIndex: 0,
  highlight: -1,
  out: localStorage.getItem('formmask.inspector.out') || './out',
};

function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function enc(value) { return encodeURIComponent(String(value)); }
function num(value, digits) {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits == null ? 2 : digits) : '—';
}
function pct(value, digits) {
  const n = Number(value);
  return Number.isFinite(n) ? (n * 100).toFixed(digits == null ? 2 : digits) + '%' : '—';
}
function leaf(path) { return String(path || '').split('/').pop(); }
function joinPath(dir, name) {
  if (!name) return '';
  if (name.charAt(0) === '/') return name;
  return String(dir || '').replace(/\\/+$/, '') + '/' + name;
}
function toast(message) {
  const el = document.createElement('div');
  el.className = 'toast'; el.textContent = message;
  $('toastarea').appendChild(el);
  setTimeout(() => el.remove(), 4500);
}
function setStatus(text, cls) {
  const el = $('status');
  el.textContent = text;
  el.className = 'status' + (cls ? ' ' + cls : '');
}
async function api(path, options) {
  const response = await fetch(path, options);
  let payload = null;
  try { payload = await response.json(); } catch (error) { payload = null; }
  if (!response.ok) {
    const message = payload && payload.error ? payload.error : ('request failed: ' + response.status);
    throw new Error(message);
  }
  return payload;
}
function pageRecords(record) {
  if (Array.isArray(record.pages)) return record.pages;
  const grouped = new Map();
  (record.fields || []).forEach(row => {
    const page = Number(row.page || 1);
    if (!grouped.has(page)) grouped.set(page, {page, page_type: row.page_type || null, status: 'masked', fields: [], verify: null, registration: null, deskew: null, warnings: []});
    grouped.get(page).fields.push(row);
  });
  return Array.from(grouped.values()).sort((a, b) => a.page - b.page);
}
function currentRecord() { return state.records[state.docIndex] || null; }
function currentPages() { const record = currentRecord(); return record ? pageRecords(record) : []; }
function currentPage() { return currentPages()[state.pageIndex] || null; }
function firstPageIndex(pages) {
  const index = pages.findIndex(page => (page.fields || []).length > 0);
  return index >= 0 ? index : 0;
}

async function loadConfig() {
  const config = await api('/api/config');
  state.config = config;
  $('configname').textContent = 'config: ' + (config.name || 'untitled') + ' · v' + (config.version || 1);
  $('configpath').textContent = config.path || 'no config path';
  $('runbtn').disabled = !config.path;
  const pages = config.reference && config.reference.pages;
  const chips = [];
  if (pages && typeof pages === 'object') {
    Object.keys(pages).forEach(type => chips.push('<span class="chip">' + esc(type) + ' → p' + esc(pages[type]) + '</span>'));
  } else {
    chips.push('<span class="chip">page_1 → p' + esc((config.reference && config.reference.page) || 1) + '</span>');
  }
  const sequence = config.recognition && config.recognition.sequence;
  if (Array.isArray(sequence) && sequence.length) {
    chips.push('<span class="chip">' + sequence.length + ' sequence step(s)</span>');
  }
  $('templatebar').innerHTML = '<b>Reference templates</b> ' + chips.join(' ');
}

async function loadPdfs() {
  state.pdfs = await api('/api/pdfs');
  const select = $('inputselect');
  select.innerHTML = '';
  if (!state.pdfs.length) {
    const option = document.createElement('option');
    option.value = ''; option.textContent = 'No PDFs found — run python samples/make_samples.py';
    select.appendChild(option);
    return;
  }
  state.pdfs.forEach(pdf => {
    const option = document.createElement('option');
    option.value = pdf.path; option.textContent = pdf.name;
    select.appendChild(option);
  });
  const reference = state.config && state.config.reference && state.config.reference.pdf;
  let chosen = state.pdfs.find(pdf => pdf.path === reference || pdf.name === leaf(reference));
  if (!chosen) chosen = state.pdfs.find(pdf => pdf.name.indexOf('multipage_statement') === 0);
  if (!chosen) chosen = state.pdfs[0];
  select.value = chosen.path;
}

function renderDocList() {
  const target = $('doclist');
  target.innerHTML = '';
  if (!state.records.length) {
    target.innerHTML = '<div class="hint">No manifest loaded.</div>';
    return;
  }
  state.records.forEach((record, index) => {
    const pages = pageRecords(record);
    const button = document.createElement('button');
    button.className = 'docitem' + (index === state.docIndex ? ' active' : '');
    button.dataset.index = String(index);
    button.innerHTML = '<b>' + esc(record.input || leaf(record.input_path)) + '</b>' +
      '<span>' + esc(pages.length || record.page_count || 0) + ' page(s) · ' + esc(record.status || 'done') +
      ' · ' + esc((record.fields || []).length) + ' field(s)</span>';
    button.addEventListener('click', () => {
      const pages = pageRecords(state.records[index]);
      state.docIndex = index; state.pageIndex = firstPageIndex(pages); state.highlight = -1;
      renderDocList(); renderPageList(); renderDetail();
    });
    target.appendChild(button);
  });
}

function renderPageList() {
  const target = $('pagelist');
  target.innerHTML = '';
  const pages = currentPages();
  if (!pages.length) {
    target.innerHTML = '<div class="hint">No pages in this record.</div>';
    return;
  }
  pages.forEach((page, index) => {
    const button = document.createElement('button');
    button.className = 'pageitem' + (index === state.pageIndex ? ' active' : '');
    button.dataset.index = String(index);
    const verify = page.verify && page.verify.status ? page.verify.status : '';
    button.innerHTML = '<span class="pnum">' + esc(page.page) + '</span>' +
      '<span class="ptype">' + esc(page.page_type || 'unrecognized') + '</span>' +
      '<span class="badge ' + esc(page.status || '') + '">' + esc(page.status || '—') + '</span>' +
      '<span class="pfields">' + esc((page.fields || []).length) + ' field(s)' +
      (verify ? ' · verify ' + esc(verify) : '') + '</span>';
    button.addEventListener('click', () => {
      state.pageIndex = index; state.highlight = -1;
      renderPageList(); renderDetail();
    });
    target.appendChild(button);
  });
}

function metric(label, value) {
  return '<div class="metric"><span class="label">' + esc(label) + '</span><span class="value">' + value + '</span></div>';
}

function renderMetrics(record, page) {
  const recognition = page.recognition || {};
  const registration = page.registration;
  const deskew = page.deskew;
  const verify = page.verify || {};
  const parts = [];
  parts.push(metric('Recognition', esc(recognition.method || '—') + ' · conf ' + num(recognition.confidence, 2)));
  parts.push(metric('Reference page', page.reference_page == null ? '—' : 'p' + esc(page.reference_page)));
  if (registration) {
    parts.push(metric('Registration', esc(registration.method || '—') + '<br>' +
      'inliers ' + pct(registration.inlier_ratio, 1) + ' · scale ' + num(registration.scale, 4) +
      '<br>angle ' + num(registration.angle_deg, 2) + '°'));
  } else {
    parts.push(metric('Registration', 'not registered'));
  }
  parts.push(metric('Deskew', deskew ? esc(deskew.mode) + ' · ' + num(deskew.angle_deg, 2) + '°' : 'none'));
  parts.push(metric('Verification', (verify.ok === false ? 'verification failed' : (verify.old_removed === false ? 'old text remains' : 'old text removed')) +
    '<br>outside ' + pct(verify.changed_outside_fields, 3)));
  parts.push(metric('Fields', esc((page.fields || []).length) + ' masked'));
  $('metrics').innerHTML = parts.join('');

  const warnings = page.warnings || [];
  $('warnings').innerHTML = warnings.length
    ? '<div class="warnings"><b>Page warnings</b>' + warnings.map(w => '• ' + esc(w)).join('<br>') + '</div>'
    : '';
}

function renderFieldTable(page) {
  const fields = page.fields || [];
  if (!fields.length) {
    $('fieldtable').innerHTML = '<thead><tr><th>Field</th><th>Kind</th><th>Status</th><th>Old → New</th><th>Anchor</th></tr></thead><tbody><tr><td colspan="5">No fields on this page.</td></tr></tbody>';
    return;
  }
  const rows = fields.map((field, index) => {
    const statusClass = String(field.status || '').indexOf('verify-failed') >= 0 ? 'verify-failed' : String(field.status || '');
    const oldText = field.old_text ? esc(field.old_text) : '<span class="hint">(empty)</span>';
    const newText = field.new_text ? esc(field.new_text) : '<span class="hint">(blank)</span>';
    return '<tr data-index="' + index + '">' +
      '<td><b>' + esc(field.name) + '</b></td>' +
      '<td>' + esc(field.kind) + '</td>' +
      '<td class="status-text ' + esc(statusClass) + '">' + esc(field.status) + '<br>' +
      '<span class="hint">' + esc(field.generator || '') + '</span></td>' +
      '<td class="mono">' + oldText + '<br>→ ' + newText + '</td>' +
      '<td>' + (field.anchor_score == null ? '—' : num(field.anchor_score, 3)) + '</td>' +
      '</tr>';
  }).join('');
  $('fieldtable').innerHTML = '<thead><tr><th>Field</th><th>Kind</th><th>Status</th><th>Old → New</th><th>Anchor</th></tr></thead><tbody>' + rows + '</tbody>';
  Array.from($('fieldtable').querySelectorAll('tbody tr[data-index]')).forEach(row => {
    row.addEventListener('click', () => {
      state.highlight = Number(row.dataset.index);
      Array.from($('fieldtable').querySelectorAll('tbody tr')).forEach(other => other.classList.remove('highlight'));
      row.classList.add('highlight');
      redrawOverlays();
    });
  });
}

function fieldColor(status) {
  const text = String(status || '');
  if (text.indexOf('verify-failed') >= 0) return '#c62828';
  if (text.indexOf('signature') >= 0 || text.indexOf('overlay') >= 0) return '#6a1b9a';
  if (text.indexOf('raster') >= 0) return '#ef6c00';
  if (text.indexOf('erased') >= 0) return '#1565c0';
  if (text.indexOf('replaced') >= 0) return '#2e7d32';
  return '#455a64';
}

function drawOverlay(canvas, img, page, boxKey, sizeKey) {
  if (!img.complete || !img.naturalWidth) return;
  const width = img.clientWidth;
  const height = img.clientHeight;
  if (!width || !height) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const preprocess = page.preprocess || {};
  const sourceWidth = Number((sizeKey === 'normalized' ? preprocess.normalized_width : preprocess.source_width) || preprocess.source_width || 612);
  const sourceHeight = Number((sizeKey === 'normalized' ? preprocess.normalized_height : preprocess.source_height) || preprocess.source_height || 792);
  const sx = width / sourceWidth;
  const sy = height / sourceHeight;
  const fields = page.fields || [];
  fields.forEach((field, index) => {
    const box = field[boxKey] || field.box_source || field.box_target;
    if (!Array.isArray(box) || box.length !== 4) return;
    const selected = index === state.highlight;
    const color = fieldColor(field.status);
    const x = box[0] * sx;
    const y = box[1] * sy;
    const w = Math.max(1, (box[2] - box[0]) * sx);
    const h = Math.max(1, (box[3] - box[1]) * sy);
    ctx.lineWidth = selected ? 4 : 2;
    ctx.strokeStyle = color;
    ctx.fillStyle = selected ? 'rgba(21,101,192,0.18)' : 'rgba(255,255,255,0.06)';
    ctx.fillRect(x, y, w, h);
    ctx.strokeRect(x, y, w, h);
    if ($('showlabels').checked) {
      const label = field.name || ('field ' + (index + 1));
      ctx.font = '11px sans-serif';
      const metrics = ctx.measureText(label);
      const labelWidth = metrics.width + 8;
      const labelHeight = 15;
      const lx = Math.max(0, Math.min(width - labelWidth, x));
      const ly = y - labelHeight >= 0 ? y - labelHeight : y + h;
      ctx.fillStyle = 'rgba(255,255,255,0.88)';
      ctx.fillRect(lx, ly, labelWidth, labelHeight);
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.strokeRect(lx, ly, labelWidth, labelHeight);
      ctx.fillStyle = color;
      ctx.fillText(label, lx + 4, ly + 11);
    }
  });
}

function redrawOverlays() {
  const page = currentPage();
  if (!page) return;
  drawOverlay($('beforecanvas'), $('beforeimg'), page, 'box_source', 'source');
  drawOverlay($('aftercanvas'), $('afterimg'), page, 'box_target', 'normalized');
}

function renderDetail() {
  const record = currentRecord();
  const pages = currentPages();
  const page = currentPage();
  if (!record || !page) {
    $('empty').hidden = false;
    $('pageview').hidden = true;
    return;
  }
  $('empty').hidden = true;
  $('pageview').hidden = false;
  $('pagetitle').textContent = 'Page ' + page.page + ' · ' + (page.page_type || 'unrecognized');
  $('pagesub').textContent = (record.input || leaf(record.input_path)) + ' · ' + (page.status || '—') + ' · ' + (page.fields || []).length + ' field(s)';
  const verifyStatus = page.verify && page.verify.status ? page.verify.status : '';
  $('pagebadges').innerHTML = '<span class="badge ' + esc(page.status || '') + '">' + esc(page.status || '—') + '</span>' +
    (verifyStatus ? '<span class="badge ' + esc(verifyStatus) + '">verify ' + esc(verifyStatus) + '</span>' : '');
  renderMetrics(record, page);
  renderFieldTable(page);

  const out = $('outdir').value.trim() || state.out;
  const inputPath = record.input_path || record.input || '';
  const outputPath = joinPath(out, record.output || '');
  $('beforeimg').onload = redrawOverlays;
  $('afterimg').onload = redrawOverlays;
  $('beforeimg').src = inputPath ? '/api/page?pdf=' + enc(inputPath) + '&page=' + enc(page.page) + '&dpi=150' : '';
  $('afterimg').src = outputPath ? '/api/page?pdf=' + enc(outputPath) + '&page=' + enc(page.page) + '&dpi=150' : '';
  $('rawjson').textContent = JSON.stringify(page, null, 2);
  state.highlight = -1;
  setTimeout(redrawOverlays, 30);
}

async function loadManifest(quiet, preferredInput) {
  const out = $('outdir').value.trim() || './out';
  $('outdir').value = out;
  state.out = out;
  localStorage.setItem('formmask.inspector.out', out);
  const records = await api('/api/manifest?out=' + enc(out));
  if (!Array.isArray(records) || !records.length) {
    state.records = []; state.docIndex = 0; state.pageIndex = 0;
    renderDocList(); renderPageList(); renderDetail();
    if (!quiet) toast('No manifest records in ' + out);
    setStatus('no records', '');
    return;
  }
  state.records = records;
  state.docIndex = preferredInput
    ? Math.max(0, records.findIndex(record => record.input_path === preferredInput || record.input === preferredInput))
    : 0;
  state.pageIndex = firstPageIndex(pageRecords(currentRecord()));
  renderDocList(); renderPageList(); renderDetail();
  setStatus(records.length + ' document(s) loaded', 'ok');
}

async function pollJob(jobId) {
  for (;;) {
    const job = await api('/api/run/' + enc(jobId));
    const docs = job.docs || [];
    const working = docs.filter(doc => doc.status === 'running').length;
    const done = docs.filter(doc => doc.status === 'done' || doc.status === 'error').length;
    setStatus('running · ' + done + '/' + docs.length + (working ? ' · ' + working + ' active' : ''), 'running');
    if (job.state !== 'running' && job.state !== 'queued') return job;
    await new Promise(resolve => setTimeout(resolve, 450));
  }
}

async function runPipeline() {
  const input = $('inputselect').value;
  if (!input) { toast('Choose an input PDF'); return; }
  const out = $('outdir').value.trim() || './out';
  const seed = Number($('seed').value || 1);
  $('outdir').value = out;
  state.out = out;
  localStorage.setItem('formmask.inspector.out', out);
  $('runbtn').disabled = true;
  setStatus('starting', 'running');
  try {
    const started = await api('/api/run', {
      method: 'POST',
      headers: {'content-type': 'application/json'},
      body: JSON.stringify({inputs: [input], seed, out}),
    });
    const job = await pollJob(started.job_id);
    if (job.state !== 'done') {
      throw new Error(job.error || 'pipeline job failed');
    }
    await loadManifest(true, input);
    setStatus('pipeline done', 'ok');
  } catch (error) {
    setStatus('error', 'error');
    toast(error.message || String(error));
  } finally {
    $('runbtn').disabled = !(state.config && state.config.path);
  }
}

async function init() {
  $('outdir').value = state.out;
  $('showlabels').addEventListener('change', redrawOverlays);
  window.addEventListener('resize', redrawOverlays);
  $('runbtn').addEventListener('click', runPipeline);
  $('loadbtn').addEventListener('click', () => loadManifest(false).catch(error => toast(error.message || String(error))));
  try { await loadConfig(); } catch (error) { toast('config: ' + (error.message || error)); }
  try { await loadPdfs(); } catch (error) { toast('pdfs: ' + (error.message || error)); }
  try { await loadManifest(true); } catch (error) { /* no previous run yet */ }
}

init();
</script>
</body>
</html>
"""
