"""Inline workbench UI served at ``/``.

Kept as one string so the workbench has no build step, CDN, or static asset
directory. The alpha React frontend lives in ``apps/web``; this module remains
the inline fallback and still pins the no-build workbench tests.
"""

from __future__ import annotations

HTML = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>formmask workbench</title>
<style>
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; font-family: sans-serif; overflow: hidden; }
button, input, select { font-family: inherit; }
#app { display: flex; flex-direction: column; height: 100vh; }
header { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid #ccc; }
header h1 { font-size: 16px; margin: 0; }
#configpath { flex: 1; padding: 4px 6px; }
#status { padding: 2px 8px; border-radius: 12px; font-size: 12px; background: #e0e0e0; }
#status.ok { background: #c8e6c9; }
#status.unsaved { background: #fff59d; }
#status.error { background: #ffcdd2; }
#status.running { background: #bbdefb; }
#readout { font-size: 12px; color: #555; white-space: nowrap; }
#toastarea { position: fixed; top: 8px; right: 8px; z-index: 100; display: flex; flex-direction: column; gap: 6px; }
.toast { background: #333; color: #fff; padding: 8px 12px; border-radius: 4px; font-size: 13px; max-width: 320px; }
#main { flex: 1; display: flex; min-height: 0; }
#left { flex: 1; min-width: 0; display: flex; flex-direction: column; }
#toolbar { display: flex; gap: 8px; padding: 6px 8px; align-items: center; border-bottom: 1px solid #eee; flex-wrap: wrap; }
#toolbar input[type=number] { width: 60px; }
#doc { flex: 1; position: relative; overflow: auto; background: #f5f5f5; }
#img { display: block; user-select: none; width: 100%; height: auto; }
#canvas { position: absolute; top: 0; left: 0; cursor: crosshair; touch-action: none; }
#right { width: 280px; border-left: 1px solid #ccc; display: flex; flex-direction: column; min-width: 0; }
body.reviewmode #left { display: none; }
body.reviewmode #right { width: 100%; }
body.reviewmode #reviewtable img { max-height: 110px; }
#tabs { display: flex; border-bottom: 1px solid #ccc; }
.tab { padding: 8px 12px; cursor: pointer; border-bottom: 2px solid transparent; font-size: 13px; }
.tab.active { border-bottom-color: #2196f3; }
.tabcontent { display: none; flex: 1; overflow: auto; padding: 10px; }
.tabcontent.active { display: block; }
.fieldcard { border: 1px solid #ccc; border-radius: 4px; padding: 8px; margin-bottom: 8px; font-size: 12px; }
.fieldcard.selected { border-color: #2196f3; background: #e3f2fd; }
.fieldcard label { display: block; margin-top: 4px; font-size: 11px; color: #555; }
.fieldcard input, .fieldcard select { width: 100%; padding: 3px 4px; margin-top: 2px; }
.fieldcard .actions { display: flex; gap: 4px; margin-top: 6px; }
.fieldcard button { flex: 1; font-size: 11px; padding: 3px; }
.secbtn { width: 100%; margin-top: 6px; padding: 6px; font-size: 12px; }
#fields .empty { color: #888; font-size: 12px; }
#runtable { width: 100%; border-collapse: collapse; font-size: 11px; margin-top: 8px; }
#runtable th, #runtable td { border: 1px solid #ccc; padding: 4px; text-align: left; }
.badge { display: inline-block; padding: 2px 6px; border-radius: 10px; font-size: 10px; }
.badge.queued { background: #eee; }
.badge.running { background: #bbdefb; }
.badge.done { background: #c8e6c9; }
.badge.error { background: #ffcdd2; }
#reviewtable { width: 100%; border-collapse: collapse; font-size: 11px; margin-top: 8px; }
#reviewtable th, #reviewtable td { border: 1px solid #ccc; padding: 4px; text-align: left; vertical-align: top; }
#reviewtable img { max-height: 90px; max-width: 100%; display: block; cursor: pointer; }
#piitable { width: 100%; border-collapse: collapse; font-size: 11px; margin-top: 8px; }
#piitable th, #piitable td { border: 1px solid #ccc; padding: 4px; text-align: left; vertical-align: top; }
#piitable img { max-height: 60px; max-width: 100%; display: block; }
#piiqueue { width: 100%; padding: 4px 6px; margin-top: 2px; }
#lightbox { position: fixed; inset: 0; background: rgba(0,0,0,0.85); display: none; align-items: center; justify-content: center; z-index: 200; flex-direction: column; padding: 20px; }
#lightbox img { max-width: 90%; max-height: 70%; background: #fff; }
#lightbox pre { background: #fff; padding: 10px; max-width: 80%; max-height: 25%; overflow: auto; font-size: 11px; margin-top: 10px; }
#lightbox .close { position: absolute; top: 10px; right: 16px; color: #fff; font-size: 24px; cursor: pointer; }
#newdialog { position: fixed; inset: 0; background: rgba(0,0,0,0.45); display: none; align-items: center; justify-content: center; z-index: 150; }
#newdialog .panel { background: #fff; border-radius: 6px; padding: 16px; width: 420px; max-width: 92vw; display: flex; flex-direction: column; gap: 8px; }
#newdialog h2 { margin: 0 0 4px; font-size: 15px; }
#newdialog label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: #555; }
#newdialog input { padding: 5px 6px; }
#newdialog .actions { display: flex; justify-content: flex-end; gap: 6px; margin-top: 4px; }
#newdialog .error { color: #c62828; font-size: 12px; min-height: 16px; }
</style>
</head>
<body>
<div id="app">
  <header>
    <h1>formmask</h1>
    <input id="configpath" type="text" placeholder="no config loaded" title="config path">
    <button id="newbtn" title="Create a project from a reference PDF">New</button>
    <button id="savebtn">Save</button>
    <button id="reloadbtn">Reload</button>
    <span id="status">idle</span>
    <span id="readout">Box (pt): —</span>
  </header>
  <div id="main">
    <div id="left">
      <div id="toolbar">
        <select id="pdfselect"></select>
        <input id="pageinput" type="number" value="1" min="1" disabled title="The annotator is pinned to reference.page">
        <button id="zoomout">−</button>
        <button id="zoomfit">fit</button>
        <button id="zoom11">1:1</button>
        <button id="zoomin">+</button>
        <span id="zoomreadout">fit</span>
      </div>
      <div id="doc">
        <img id="img" src="" alt="page">
        <canvas id="canvas"></canvas>
      </div>
    </div>
    <div id="right">
      <div id="tabs">
        <div class="tab active" data-tab="fields" id="tab-fields">Fields</div>
        <div class="tab" data-tab="run" id="tab-run">Run</div>
        <div class="tab" data-tab="review" id="tab-review">Review</div>
        <div class="tab" data-tab="pii" id="tab-pii">PII</div>
      </div>
      <div id="content-fields" class="tabcontent active">
        <div id="v2note" class="empty" style="display:none">This is a v2 config. The inline editor is v1-only; edit and save it in apps/web.</div>
        <div id="fields"></div>
        <button class="secbtn" id="addcenter">Add field at page centre</button>
        <button class="secbtn" id="sortfields">Sort by y then x</button>
        <button class="secbtn" id="clearfields">Clear all</button>
      </div>
      <div id="content-run" class="tabcontent">
        <label style="font-size:12px">Input directory</label>
        <div style="display:flex;gap:4px">
          <input id="rundir" type="text" style="flex:1">
          <button id="scanbtn">Scan</button>
        </div>
        <div id="filelist" style="margin:8px 0;max-height:160px;overflow:auto;font-size:12px"></div>
        <label style="font-size:12px">Seed</label>
        <input id="runseed" type="number" value="1" style="width:80px">
        <label style="font-size:12px">Output directory</label>
        <input id="runout" type="text" value="./out" style="width:100%">
        <label style="font-size:12px;display:block"><input type="checkbox" id="allowunrecognized"> Accept unrecognized pages</label>
        <label style="font-size:12px;display:block"><input type="checkbox" id="requireregistration"> Require registration</label>
        <label style="font-size:12px;display:block"><input type="checkbox" id="requirepagetypes"> Require page types</label>
        <button class="secbtn" id="runbtn">Run batch</button>
        <button class="secbtn" id="cancelbtn" style="display:none">Cancel</button>
        <div id="runsummary" style="font-size:12px;margin-top:8px"></div>
        <table id="runtable"></table>
      </div>
      <div id="content-review" class="tabcontent">
        <label style="font-size:12px">Output directory</label>
        <div style="display:flex;gap:4px">
          <input id="reviewout" type="text" style="flex:1">
          <button id="reviewload">Load</button>
        </div>
        <label style="font-size:12px;display:block;margin-top:6px"><input type="checkbox" id="hidereviewed"> Hide reviewed</label>
        <div id="reviewcounter" style="font-size:12px;margin:4px 0"></div>
        <table id="reviewtable"></table>
      </div>
      <div id="content-pii" class="tabcontent">
        <label style="font-size:12px">Detector</label>
        <select id="piidetector">
          <option value="regex">regex</option>
          <option value="presidio">presidio (optional extra)</option>
        </select>
        <button class="secbtn" id="piiscan">Scan current page for PII</button>
        <label style="font-size:12px;display:block;margin-top:8px">Or load a run queue</label>
        <input id="piiqueue" placeholder="run output directory">
        <button class="secbtn" id="piiloadqueue">Load pii_queue.jsonl</button>
        <div id="piisummary" style="font-size:12px;margin:8px 0"></div>
        <table id="piitable"></table>
        <button class="secbtn" id="piiaccept" disabled>Accept selected as fields</button>
      </div>
    </div>
  </div>
  <div id="newdialog">
    <div class="panel">
      <h2>New project</h2>
      <label>Reference PDF
        <input id="newpdf" list="newpdflist" placeholder="/path/to/form.pdf">
        <datalist id="newpdflist"></datalist>
      </label>
      <label>Project name
        <input id="newname" placeholder="form">
      </label>
      <label>Config file
        <input id="newconfig" placeholder="form.yaml">
      </label>
      <div id="newerror" class="error"></div>
      <div class="actions">
        <button id="newcancel">Cancel</button>
        <button id="newcreate">Create</button>
      </div>
    </div>
  </div>
  <div id="toastarea"></div>
  <div id="lightbox">
    <span class="close" id="lightboxclose">&times;</span>
    <img id="lightimg" src="" alt="crop">
    <pre id="lightjson"></pre>
  </div>
</div>
<script>
const $ = id => document.getElementById(id);
const state = {
  configPath: '',
  name: 'untitled',
  reference: {pdf: '', page: 1, dpi: 150},
  defaults: {search_radius: 60, min_anchor_score: 0.72},
  rawConfig: null,
  isV2: false,
  fields: [],
  pdfs: [],
  selected: -1,
  zoomMode: 'fit',
  page: 1,
  unsaved: false,
  job: null,
  lastOut: localStorage.getItem('formmask.lastOut') || './out',
  lastRunDir: localStorage.getItem('formmask.lastRunDir') || '',
  piiCandidates: [],
  piiSource: 'scan',
};
const gens = ['person_name','first_name','last_name','email','phone','digits','date','address','company','pick','constant','blank','signature_scribble'];

function toast(msg) {
  const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg;
  $('toastarea').appendChild(t);
  setTimeout(() => t.remove(), 4000);
}
function setStatus(s) {
  const el = $('status'); el.textContent = s; el.className = '';
  if (s === 'ok' || s === 'saved') el.classList.add('ok');
  else if (s === 'unsaved') el.classList.add('unsaved');
  else if (s === 'running' || s === 'saving') el.classList.add('running');
  else if (s === 'error') el.classList.add('error');
}
function markUnsaved() { state.unsaved = true; setStatus('unsaved'); $('savebtn').disabled = state.isV2; updatePiiAccept(); }
function markSaved() { state.unsaved = false; setStatus('ok'); $('savebtn').disabled = true; updatePiiAccept(); }

function enc(s) { return encodeURIComponent(s); }
function escHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let err = 'request failed';
    try { const j = await r.json(); err = j.error || err; } catch (e) {}
    toast(err);
    throw new Error(err);
  }
  return r;
}

async function loadConfig() {
  try {
    const path = $('configpath').value || state.configPath;
    const r = await api('/api/config' + (path ? `?path=${enc(path)}` : ''));
    const cfg = await r.json();
    const {path: cfgPath, valid: _valid, validation_error: _validationError, ...rawCfg} = cfg;
    state.rawConfig = rawCfg;
    state.isV2 = Boolean(
      (Number(rawCfg.version) || 1) >= 2 ||
      (rawCfg.reference && rawCfg.reference.pages && Object.keys(rawCfg.reference.pages).length)
    );
    state.configPath = cfgPath || '';
    state.name = cfg.name || 'untitled';
    state.reference = Object.assign({pdf:'',page:1,dpi:150}, cfg.reference || {});
    state.reference.page = Number(state.reference.page) || 1;
    state.reference.dpi = Number(state.reference.dpi) || 150;
    state.defaults = cfg.defaults || {search_radius:60,min_anchor_score:0.72};
    state.fields = (cfg.fields || []).map(f => ({verify:true, erase_graphics:'bands', page: 1, ...f}));
    state.page = state.reference.page || 1;
    $('configpath').value = state.configPath;
    $('pageinput').value = state.page;
    $('v2note').style.display = state.isV2 ? 'block' : 'none';
    state.selected = -1;
    renderFields();
    markSaved();
    loadPage();
  } catch (e) { toast('no config loaded'); setStatus('idle'); }
}

async function loadPdfs() {
  const ref = String(state.reference.pdf || '').split(String.fromCharCode(92)).join('/');
  const slash = ref.lastIndexOf('/');
  const dir = ref ? (slash > 0 ? ref.slice(0, slash) : '.') : '';
  const query = dir ? `?dir=${enc(dir)}` : (state.configPath ? `?config=${enc(state.configPath)}` : '');
  const r = await api('/api/pdfs' + query);
  state.pdfs = await r.json();
  const sel = $('pdfselect'); sel.innerHTML = '';
  state.pdfs.forEach(p => {
    const o = document.createElement('option'); o.value = p.path; o.textContent = p.name;
    if (p.path === state.reference.pdf || p.name === (state.reference.pdf || '').split('/').pop()) o.selected = true;
    sel.appendChild(o);
  });
  if (!sel.value && state.pdfs.length) sel.selectedIndex = 0;
  if (sel.value && !state.reference.pdf) {
    const chosen = state.pdfs.find(p => p.path === sel.value);
    state.reference.pdf = chosen ? (chosen.relative || chosen.path) : sel.value;
  }
}

function loadPage() {
  if (!state.reference.pdf) return;
  const img = $('img');
  img.src = `/api/page?pdf=${enc(state.reference.pdf)}&page=${state.page}&dpi=${state.reference.dpi}`;
}

function newProjectName(pdf) {
  const name = String(pdf || '').split(String.fromCharCode(92)).join('/').split('/').pop() || '';
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(0, dot) : name;
}
function newProjectPath(pdf) {
  const norm = String(pdf || '').split(String.fromCharCode(92)).join('/');
  const stem = newProjectName(pdf);
  if (!stem) return '';
  const slash = norm.lastIndexOf('/');
  return slash >= 0 ? norm.slice(0, slash + 1) + stem + '.yaml' : stem + '.yaml';
}
function fillNewDefaults(pdf) {
  if (!$('newname').dataset.touched) $('newname').value = newProjectName(pdf);
  if (!$('newconfig').dataset.touched) $('newconfig').value = newProjectPath(pdf);
}
async function openNewProject() {
  const current = $('pdfselect').value || state.reference.pdf || '';
  $('newerror').textContent = '';
  delete $('newname').dataset.touched;
  delete $('newconfig').dataset.touched;
  $('newname').value = '';
  $('newconfig').value = '';
  $('newpdf').value = current;
  fillNewDefaults(current);
  $('newdialog').style.display = 'flex';
  try {
    const r = await api('/api/pdfs');
    const files = await r.json();
    const list = $('newpdflist');
    list.innerHTML = '';
    files.forEach(f => {
      const option = document.createElement('option');
      option.value = f.path;
      option.label = f.name;
      list.appendChild(option);
    });
  } catch (e) {}
}
async function createProject() {
  const pdf = $('newpdf').value.trim();
  const name = $('newname').value.trim() || newProjectName(pdf);
  const path = $('newconfig').value.trim() || newProjectPath(pdf);
  const error = $('newerror');
  error.textContent = '';
  if (!pdf) { error.textContent = 'Choose a reference PDF.'; return; }
  if (!path) { error.textContent = 'Choose a config path.'; return; }
  if (state.unsaved && !confirm('Discard unsaved config changes?')) return;
  const body = {pdf, name, path};
  try {
    let r = await fetch('/api/projects', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify(body)});
    let payload = await r.json();
    if (r.status === 409) {
      if (!confirm(payload.error ? payload.error + '. Replace it?' : 'Config exists. Replace it?')) return;
      r = await fetch('/api/projects', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify(Object.assign({}, body, {overwrite:true}))});
      payload = await r.json();
    }
    if (!r.ok) { error.textContent = payload.error || 'Could not create the project.'; return; }
    $('newdialog').style.display = 'none';
    state.configPath = payload.path;
    $('configpath').value = payload.path;
    toast('created ' + payload.path);
    await loadConfig();
    await loadPdfs();
  } catch (e) {
    error.textContent = 'Could not create the project.';
  }
}

function getMetrics() {
  const img = $('img');
  const rect = img.getBoundingClientRect();
  return { rect, sx: rect.width ? img.naturalWidth / rect.width : 1, sy: rect.height ? img.naturalHeight / rect.height : 1, dpi: state.reference.dpi };
}
function canvasToPt(cx, cy) {
  const crect = $('canvas').getBoundingClientRect();
  const m = getMetrics();
  return [(cx - crect.left) * m.sx * 72 / m.dpi, (cy - crect.top) * m.sy * 72 / m.dpi];
}
function ptToCanvas(ptx, pty) {
  const m = getMetrics();
  return [ptx * m.dpi / 72 / m.sx, pty * m.dpi / 72 / m.sy];
}

function applyZoom() {
  const img = $('img'); if (!img.naturalWidth) return;
  const doc = $('doc');
  let scale;
  if (state.zoomMode === 'fit') {
    scale = (doc.clientWidth - 4) / img.naturalWidth;
  } else {
    scale = Math.max(0.25, Math.min(4, state.zoomMode));
  }
  img.style.width = (img.naturalWidth * scale) + 'px';
  img.style.height = (img.naturalHeight * scale) + 'px';
  const c = $('canvas');
  c.width = img.clientWidth; c.height = img.clientHeight;
  c.style.width = img.clientWidth + 'px'; c.style.height = img.clientHeight + 'px';
  $('zoomreadout').textContent = state.zoomMode === 'fit' ? 'fit' : (scale * 100).toFixed(0) + '%';
  draw();
}

function drawBox(ctx, f, selected) {
  const p0 = ptToCanvas(f.box[0], f.box[1]);
  const p1 = ptToCanvas(f.box[2], f.box[3]);
  const x = Math.min(p0[0], p1[0]), y = Math.min(p0[1], p1[1]);
  const w = Math.abs(p1[0] - p0[0]), h = Math.abs(p1[1] - p0[1]);
  ctx.strokeStyle = selected ? '#2196f3' : '#f44336';
  ctx.lineWidth = selected ? 2.5 : 1.5;
  ctx.setLineDash(selected ? [] : [5, 3]);
  ctx.strokeRect(x, y, w, h);
  if (selected) {
    ctx.fillStyle = 'rgba(33,150,243,0.15)';
    ctx.fillRect(x, y, w, h);
    ctx.fillStyle = '#2196f3';
    ctx.fillRect(x + w - 8, y + h - 8, 8, 8);
  }
}
function draw() {
  const c = $('canvas'); const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  state.fields.forEach((f, i) => drawBox(ctx, f, i === state.selected));
}
function drawTemp(box) {
  const c = $('canvas'); const ctx = c.getContext('2d');
  const p0 = ptToCanvas(box[0], box[1]);
  const p1 = ptToCanvas(box[2], box[3]);
  const x = Math.min(p0[0], p1[0]), y = Math.min(p0[1], p1[1]);
  const w = Math.abs(p1[0] - p0[0]), h = Math.abs(p1[1] - p0[1]);
  ctx.strokeStyle = '#f44336'; ctx.setLineDash([5, 3]); ctx.strokeRect(x, y, w, h);
}
function updateReadout(box) {
  $('readout').textContent = box ? `Box (pt): ${box.map(v => v.toFixed(1)).join(', ')}` : 'Box (pt): —';
}

let mode = null, startPt = null, startBox = null, currentBox = null;
$('canvas').addEventListener('pointerdown', e => {
  e.preventDefault();
  const crect = $('canvas').getBoundingClientRect();
  const px = e.clientX, py = e.clientY;
  const pt = canvasToPt(px, py);
  // handle of selected
  if (state.selected >= 0) {
    const f = state.fields[state.selected];
    const h = ptToCanvas(f.box[2], f.box[3]);
    if (Math.abs(px - (crect.left + h[0])) <= 8 && Math.abs(py - (crect.top + h[1])) <= 8) {
      mode = 'resize'; startPt = pt; startBox = [...f.box]; return;
    }
    const p0 = ptToCanvas(f.box[0], f.box[1]);
    const x0 = Math.min(p0[0], h[0]), x1 = Math.max(p0[0], h[0]);
    const y0 = Math.min(p0[1], h[1]), y1 = Math.max(p0[1], h[1]);
    if (px >= crect.left + x0 && px <= crect.left + x1 && py >= crect.top + y0 && py <= crect.top + y1) {
      mode = 'move'; startPt = pt; startBox = [...f.box]; return;
    }
  }
  // hit any box
  for (let i = state.fields.length - 1; i >= 0; i--) {
    const f = state.fields[i];
    const p0 = ptToCanvas(f.box[0], f.box[1]);
    const p1 = ptToCanvas(f.box[2], f.box[3]);
    const x0 = Math.min(p0[0], p1[0]), x1 = Math.max(p0[0], p1[0]);
    const y0 = Math.min(p0[1], p1[1]), y1 = Math.max(p0[1], p1[1]);
    if (px >= crect.left + x0 && px <= crect.left + x1 && py >= crect.top + y0 && py <= crect.top + y1) {
      selectField(i); mode = 'move'; startPt = pt; startBox = [...f.box]; return;
    }
  }
  mode = 'new'; startPt = pt; state.selected = -1; renderFields(); draw();
});
$('canvas').addEventListener('pointermove', e => {
  if (!mode) return;
  const pt = canvasToPt(e.clientX, e.clientY);
  if (mode === 'new') {
    currentBox = [Math.min(startPt[0], pt[0]), Math.min(startPt[1], pt[1]), Math.max(startPt[0], pt[0]), Math.max(startPt[1], pt[1])];
    draw(); drawTemp(currentBox); updateReadout(currentBox);
  } else if (mode === 'move') {
    const dx = pt[0] - startPt[0], dy = pt[1] - startPt[1];
    currentBox = [startBox[0] + dx, startBox[1] + dy, startBox[2] + dx, startBox[3] + dy];
    state.fields[state.selected].box = currentBox;
    draw(); updateReadout(currentBox); markUnsaved();
  } else if (mode === 'resize') {
    currentBox = [...state.fields[state.selected].box];
    currentBox[2] = pt[0]; currentBox[3] = pt[1];
    state.fields[state.selected].box = currentBox;
    draw(); updateReadout(currentBox); markUnsaved();
  }
});
$('canvas').addEventListener('pointerup', e => {
  if (mode === 'new' && currentBox) {
    const w = currentBox[2] - currentBox[0], h = currentBox[3] - currentBox[1];
    if (w > 2 && h > 2) {
      // New v1 fields target page 1, matching the loader's default for
      // existing fields.  The annotator frame stays pinned to reference.page,
      // which is not necessarily the target page.
      state.fields.push({name: `field_${state.fields.length + 1}`, page: 1, kind: 'text', generator: {type: 'person_name'}, verify: true, erase_graphics: 'bands', box: currentBox});
      state.selected = state.fields.length - 1;
      markUnsaved(); renderFields();
    }
  }
  mode = null; startPt = null; startBox = null; currentBox = null; draw();
});
$('canvas').addEventListener('pointercancel', () => {
  if ((mode === 'move' || mode === 'resize') && startBox && state.selected >= 0) {
    state.fields[state.selected].box = [...startBox];
  }
  mode = null; startPt = null; startBox = null; currentBox = null;
  updateReadout(null); draw();
});

function selectField(i) {
  state.selected = i;
  renderFields();
  draw();
}
function deleteField(i) {
  state.fields.splice(i, 1);
  if (state.selected === i) state.selected = -1;
  else if (state.selected > i) state.selected--;
  markUnsaved(); renderFields(); draw();
}
function duplicateField(i) {
  const f = JSON.parse(JSON.stringify(state.fields[i]));
  f.name = f.name + '_copy';
  const n = state.fields.length + 1;
  f.name = `field_${n}`;
  f.box = [f.box[0]+10, f.box[1]+10, f.box[2]+10, f.box[3]+10];
  state.fields.splice(i+1, 0, f);
  markUnsaved(); renderFields();
}
function generatorParamsHTML(f, i) {
  const t = f.generator.type || 'blank';
  let html = '';
  if (t === 'digits') {
    html += `<label>separator</label><input value="${escHtml(f.generator.separator||'auto')}" onchange="updateGen(${i},'separator',this.value)">`;
    html += `<label>groups</label><input value="${escHtml((f.generator.groups||[]).join(' '))}" onchange="updateGen(${i},'groups',this.value.split(' ').filter(Boolean).map(Number))">`;
  } else if (t === 'date') {
    html += `<label>format</label><input value="${escHtml(f.generator.format||'auto')}" onchange="updateGen(${i},'format',this.value)">`;
    html += `<label>min_age</label><input type=\"number\" value="${escHtml(f.generator.min_age||18)}" onchange="updateGen(${i},'min_age',Number(this.value))">`;
    html += `<label>max_age</label><input type=\"number\" value="${escHtml(f.generator.max_age||90)}" onchange="updateGen(${i},'max_age',Number(this.value))">`;
  } else if (t === 'pick') {
    html += `<label>choices (comma separated)</label><input value="${escHtml((f.generator.choices||[]).join(', '))}" onchange="updateGen(${i},'choices',this.value.split(',').map(s=>s.trim()))">`;
  } else if (t === 'constant') {
    html += `<label>value</label><input value="${escHtml(f.generator.value||'')}" onchange="updateGen(${i},'value',this.value)">`;
  } else if (t === 'overlay_image' || f.kind === 'overlay_image') {
    html += `<label>image path</label><input value="${escHtml(f.generator.image||'')}" onchange="updateGen(${i},'image',this.value)">`;
  }
  if (f.kind === 'region') {
    html += `<label>erase_graphics</label><select onchange="updateField(${i},'erase_graphics',this.value)"><option value="bands" ${f.erase_graphics==='bands'?'selected':''}>bands</option><option value="touched" ${f.erase_graphics==='touched'?'selected':''}>touched</option><option value="none" ${f.erase_graphics==='none'?'selected':''}>none</option></select>`;
  }
  return html;
}
function renderFields() {
  const c = $('fields');
  if (!state.fields.length) { c.innerHTML = '<div class="empty">No fields. Draw a box on the page.</div>'; return; }
  c.innerHTML = '';
  state.fields.forEach((f, i) => {
    const d = document.createElement('div'); d.className = 'fieldcard' + (i===state.selected?' selected':'');
    d.innerHTML = `<input value="${escHtml(f.name)}" onchange="updateField(${i},'name',this.value)">` +
      `<label>kind</label><select onchange="updateField(${i},'kind',this.value); renderFields(); draw();">` +
      `<option value="text" ${f.kind==='text'?'selected':''}>text</option>` +
      `<option value="blank" ${f.kind==='blank'?'selected':''}>blank</option>` +
      `<option value="region" ${f.kind==='region'?'selected':''}>region</option>` +
      `<option value="overlay_image" ${f.kind==='overlay_image'?'selected':''}>overlay_image</option></select>` +
      `<label>generator</label><select onchange="updateGen(${i},'type',this.value); renderFields();">` +
      gens.map(g => `<option value="${g}" ${(f.generator.type||'blank')===g?'selected':''}>${g}</option>`).join('') + '</select>' +
      generatorParamsHTML(f, i) +
      `<label><input type="checkbox" ${f.verify!==false?'checked':''} onchange="updateField(${i},'verify',this.checked)"> verify</label>` +
      `<div class="actions"><button onclick="selectField(${i})">Select</button><button onclick="duplicateField(${i})">Dup</button><button onclick="deleteField(${i})">Del</button></div>`;
    c.appendChild(d);
  });
}
function updateField(i, k, v) {
  state.fields[i][k] = v; markUnsaved(); draw();
}
function updateGen(i, k, v) {
  state.fields[i].generator[k] = v; markUnsaved();
}

function addCenterField() {
  const img = $('img');
  const wpt = img.naturalWidth * 72 / state.reference.dpi;
  const hpt = img.naturalHeight * 72 / state.reference.dpi;
  const cx = wpt / 2, cy = hpt / 2;
  // Match the loader's v1 default; the page view is the reference frame.
  state.fields.push({name: `field_${state.fields.length+1}`, page: 1, kind: 'text', generator: {type:'person_name'}, verify:true, erase_graphics:'bands', box: [cx-40, cy-10, cx+40, cy+10]});
  markUnsaved(); renderFields(); draw();
}
function sortFields() {
  const selected = state.selected >= 0 ? state.fields[state.selected] : null;
  state.fields.sort((a,b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
  state.selected = selected ? state.fields.indexOf(selected) : -1;
  markUnsaved(); renderFields(); draw();
}

async function saveConfig() {
  const path = $('configpath').value || state.configPath;
  if (!path) { toast('no config path'); return; }
  if (state.isV2) {
    toast('v2 configs must be edited and saved in apps/web');
    return;
  }
  const payload = state.rawConfig
    ? JSON.parse(JSON.stringify(state.rawConfig))
    : {version: 1, name: state.name, reference: state.reference, defaults: state.defaults, fields: []};
  payload.version = payload.version || 1;
  payload.name = state.name;
  payload.reference = JSON.parse(JSON.stringify(state.reference));
  payload.defaults = JSON.parse(JSON.stringify(state.defaults));
  payload.fields = state.fields.map(f => JSON.parse(JSON.stringify(f)));
  delete payload.path;
  delete payload.valid;
  delete payload.validation_error;
  setStatus('saving');
  try {
    const r = await api('/api/config' + (path ? `?path=${enc(path)}` : ''), {method: 'POST', headers: {'content-type':'application/json'}, body: JSON.stringify(payload)});
    const j = await r.json();
    state.configPath = j.path; $('configpath').value = j.path;
    state.rawConfig = payload;
    markSaved(); toast('saved ' + j.path);
  } catch (e) { setStatus('error'); }
}

function setupTabs() {
  document.querySelectorAll('.tab').forEach(t => t.onclick = () => switchTab(t.dataset.tab));
}
function setupKeyboard() {
  document.addEventListener('keydown', e => {
    const tag = document.activeElement?.tagName;
    if (e.key === 'Escape') { state.selected = -1; renderFields(); draw(); $('lightbox').style.display = 'none'; }
    if ((e.key === 'Delete' || e.key === 'Backspace') && state.selected >= 0 && tag !== 'INPUT' && tag !== 'SELECT' && tag !== 'TEXTAREA') {
      e.preventDefault(); deleteField(state.selected);
    }
    if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); saveConfig(); }
  });
}

let pollTimer = null;
async function scanRunDir() {
  const dir = $('rundir').value;
  if (!dir) return;
  const r = await api('/api/pdfs?dir=' + enc(dir));
  const files = await r.json();
  const list = $('filelist'); list.innerHTML = '';
  files.forEach(f => {
    const lbl = document.createElement('label'); lbl.style.display = 'block';
    const ref = state.reference.pdf;
    const isRef = f.path === ref || (ref && f.name === ref.split('/').pop());
    lbl.innerHTML = `<input type="checkbox" class="runfile" value="${escHtml(enc(f.path))}" ${isRef?'checked':''}> ${escHtml(f.name)}`;
    list.appendChild(lbl);
  });
}
function gatherInputs() {
  return Array.from(document.querySelectorAll('.runfile:checked')).map(cb => decodeURIComponent(cb.value));
}
async function startRun() {
  const inputs = gatherInputs();
  const seed = Number($('runseed').value) || 1;
  const out = $('runout').value || './out';
  const allowUnrecognized = $('allowunrecognized').checked;
  const requireRegistration = $('requireregistration').checked;
  const requirePageTypes = $('requirepagetypes').checked;
  if (!inputs.length) { toast('no inputs selected'); return; }
  try {
    const r = await api('/api/run', {method: 'POST', headers: {'content-type':'application/json'}, body: JSON.stringify({config: state.configPath || undefined, inputs, seed, out, allow_unrecognized: allowUnrecognized, require_registration: requireRegistration, require_page_types: requirePageTypes})});
    const j = await r.json();
    state.job = j.job_id; state.lastOut = out; localStorage.setItem('formmask.lastOut', out);
    $('cancelbtn').style.display = '';
    setStatus('running');
    $('runsummary').textContent = '';
    $('runtable').innerHTML = '<tr><th>input</th><th>status</th><th>fields</th><th>elapsed</th></tr>';
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollRun, 800);
  } catch (e) {}
}
async function cancelRun() {
  if (!state.job) return;
  await api('/api/job/' + state.job + '/cancel', {method: 'POST'});
  toast('cancelling');
}
async function pollRun() {
  if (!state.job) return;
  try {
    const r = await api('/api/run/' + state.job);
    const j = await r.json();
    renderRunTable(j);
    if (j.state === 'done' || j.state === 'verify-failed' || j.state === 'needs-review' || j.state === 'cancelled' || j.state === 'error') {
      clearInterval(pollTimer); pollTimer = null; $('cancelbtn').style.display = 'none';
      setStatus(j.state === 'error' ? 'error' : (j.state === 'cancelled' || j.state === 'verify-failed' || j.state === 'needs-review' ? 'unsaved' : 'ok'));
      const total = j.docs.length;
      const done = j.docs.filter(d => d.status === 'done' || d.status === 'verify-failed').length;
      const verifyFailed = j.docs.filter(d => d.status === 'verify-failed').length;
      const warns = j.docs.reduce((a,d) => a + (d.warnings||[]).length, 0);
      const needsReview = j.state === 'needs-review' ? ', needs review' : '';
      $('runsummary').innerHTML = `${done}/${total} documents, ${warns} warnings${verifyFailed ? `, ${verifyFailed} verify failed` : ''}${needsReview} <button id="reviewbtn">Review results →</button>`;
      const reviewOut = j.run_dir || j.out;
      state.lastRunDir = reviewOut;
      localStorage.setItem('formmask.lastRunDir', reviewOut);
      $('reviewout').value = reviewOut;
      $('piiqueue').value = reviewOut;
      $('reviewbtn').onclick = () => { $('reviewout').value = reviewOut; loadReview(); switchTab('review'); };
    }
  } catch (e) {}
}
function renderRunTable(j) {
  const t = $('runtable');
  if (!t.rows.length) t.innerHTML = '<tr><th>input</th><th>status</th><th>fields</th><th>elapsed</th></tr>';
  j.docs.forEach((d, i) => {
    let row = t.rows[i + 1];
    if (!row) { row = t.insertRow(); }
    row.innerHTML = `<td>${escHtml(d.input)}</td><td><span class="badge ${escHtml(d.status)}">${escHtml(d.status)}</span>${d.error?` <details><summary>error</summary>${escHtml(d.error)}</details>`:''}</td><td>${escHtml(d.fields)}</td><td>${escHtml((d.elapsed_s||0).toFixed(1))}s</td>`;
  });
}
function switchTab(name) {
  document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x.dataset.tab === name));
  document.querySelectorAll('.tabcontent').forEach(x => x.classList.toggle('active', x.id === 'content-' + name));
  document.body.classList.toggle('reviewmode', name === 'review');
}
function setupRun() {
  const refDir = state.reference.pdf ? state.reference.pdf.split(String.fromCharCode(92)).join('/').split('/').slice(0,-1).join('/') : '.';
  $('rundir').value = refDir || '.';
  $('runout').value = state.lastOut;
  $('scanbtn').onclick = scanRunDir;
  $('runbtn').onclick = startRun;
  $('cancelbtn').onclick = cancelRun;
}

let reviewRecords = [];
function reviewKey(out, rec, field) {
  const run = rec && rec.run_id ? `${rec.run_id}.` : '';
  const page = field && typeof field === 'object' ? (field.page ?? 1) : '';
  const name = field && typeof field === 'object' ? field.name : field;
  return `formmask.reviewed.${out}.${run}${rec.input}.${page}.${name}`;
}
function isReviewed(key) { return localStorage.getItem(key) === '1'; }
function setReviewed(key, val) { localStorage.setItem(key, val ? '1' : ''); updateReviewCounter(); filterReview(); }
function updateReviewCounter() {
  const out = $('reviewout').value;
  let rev = 0;
  let total = 0;
  reviewRecords.forEach(rec => (rec.fields || []).forEach(f => {
    total++;
    if (isReviewed(reviewKey(out, rec, f))) rev++;
  }));
  $('reviewcounter').textContent = `${rev} / ${total} reviewed`;
}
function filterReview() {
  const hide = $('hidereviewed').checked;
  document.querySelectorAll('#reviewtable tbody tr').forEach(tr => {
    tr.style.display = (hide && isReviewed(tr.dataset.key)) ? 'none' : '';
  });
  updateReviewCounter();
}
async function loadReview() {
  const out = $('reviewout').value;
  if (!out) return;
  try {
    const r = await api('/api/manifest?out=' + enc(out));
    reviewRecords = await r.json();
    const t = $('reviewtable');
    let html = '<thead><tr><th>ok</th><th>doc</th><th>field</th><th>before</th><th>after</th><th>old → new</th></tr></thead><tbody>';
    reviewRecords.forEach(rec => {
      (rec.fields || []).forEach(f => {
        // Never fall back to a reference/source box for the output crop: a
        // failed field has no target-frame box and the output page may not
        // even exist. Mirror the SPA's target-only lookup.
        const targetBox = Array.isArray(f.box_target) && f.box_target.length === 4 ? f.box_target : null;
        const sourceBox = [f.box_source, f.box_ref, f.box_target, f.box].find(b => Array.isArray(b) && b.length === 4) || null;
        const fieldPage = Number(f.page || 1);
        const pageCount = Number(rec.page_count || 0);
        const sourcePageMissing = pageCount > 0 && fieldPage > pageCount;
        const before = sourceBox && !sourcePageMissing ? `/api/crop?pdf=${enc(rec.input_path || '')}&page=${fieldPage}&box=${sourceBox.join(',')}&dpi=200&pad=4` : '';
        const after = targetBox ? `/api/crop?pdf=${enc(out + '/' + rec.output)}&page=${fieldPage}&box=${targetBox.join(',')}&dpi=200&pad=4` : '';
        const key = reviewKey(out, rec, f);
        const fieldJson = escHtml(JSON.stringify(f));
        const beforeCell = before
          ? `<img src="${escHtml(before)}" data-field="${fieldJson}" onclick="showLightbox(this.src,JSON.parse(this.dataset.field))">`
          : `<span class="hint">${sourcePageMissing ? 'no source page' : 'no source box'}</span>`;
        const afterCell = after
          ? `<img src="${escHtml(after)}" data-field="${fieldJson}" onclick="showLightbox(this.src,JSON.parse(this.dataset.field))">`
          : '<span class="hint">no target box</span>';
        html += `<tr data-key="${escHtml(key)}"><td><input type="checkbox" ${isReviewed(key)?'checked':''} onchange="setReviewed(this.closest('tr').dataset.key,this.checked)"></td>` +
          `<td>${escHtml(rec.input)}</td><td>${escHtml(f.name)}</td>` +
          `<td>${beforeCell}</td>` +
          `<td>${afterCell}</td>` +
          `<td>${escHtml(f.old_text || '')} → ${escHtml(f.new_text || '')}</td></tr>`;
      });
    });
    html += '</tbody>';
    t.innerHTML = html;
    updateReviewCounter();
  } catch (e) {}
}
function showLightbox(src, fld) {
  $('lightimg').src = src; $('lightjson').textContent = JSON.stringify(fld, null, 2);
  $('lightbox').style.display = 'flex';
}
function setupReview() {
  $('reviewout').value = state.lastRunDir || state.lastOut;
  $('reviewload').onclick = loadReview;
  $('hidereviewed').onchange = filterReview;
  $('lightboxclose').onclick = () => $('lightbox').style.display = 'none';
  $('lightbox').onclick = e => { if (e.target.id === 'lightbox') $('lightbox').style.display = 'none'; };
}

function updatePiiAccept() {
  const checked = document.querySelectorAll('.piicb:checked');
  $('piiaccept').disabled = !checked.length || state.unsaved;
}
function renderPii(result) {
  const candidates = state.piiCandidates;
  const queued = state.piiSource === 'queue';
  const table = $('piitable');
  if (!candidates.length) {
    table.innerHTML = '';
    $('piisummary').textContent = result
      ? (queued ? 'No queued PII candidates.' : 'No PII candidates on this page.')
      : (queued ? 'Could not load the PII queue.' : 'PII scan failed.');
    $('piiaccept').disabled = true;
    return;
  }
  const page = (result && result.data && result.data.page) || state.page;
  const ready = candidates.filter(c => (c.box_ref || []).length === 4).length;
  $('piisummary').textContent = `${candidates.length} ${queued ? 'queued ' : ''}candidate(s), ${ready} field-ready`;
  let html = '<thead><tr><th></th><th>type</th><th>score</th><th>text</th><th>crop</th></tr></thead><tbody>';
  candidates.forEach((c, i) => {
    const rawBox = c.box_source && c.box_source.length === 4 ? c.box_source : c.box;
    const box = rawBox && rawBox.length === 4 ? rawBox.join(',') : '';
    const pdf = c.input_path || state.reference.pdf;
    const crop = box && pdf
      ? `<img src="/api/crop?pdf=${enc(pdf)}&page=${c.page || page}&box=${enc(box)}&dpi=200&pad=4">`
      : '';
    const mapped = (c.box_ref || []).length === 4;
    html += `<tr><td><input type="checkbox" class="piicb" data-index="${i}" ${mapped ? '' : 'disabled'}></td>` +
      `<td>${escHtml(c.pii_type)}</td><td>${Number(c.confidence).toFixed(2)}</td>` +
      `<td>${escHtml(c.text)}${mapped ? '' : ' <span class="hint">(no ref box)</span>'}</td>` +
      `<td>${crop}</td></tr>`;
  });
  html += '</tbody>';
  table.innerHTML = html;
  document.querySelectorAll('.piicb').forEach(cb => cb.addEventListener('change', updatePiiAccept));
  updatePiiAccept();
}
async function scanPii() {
  const pdf = state.reference.pdf;
  if (!pdf) { toast('no PDF selected'); return; }
  $('piiscan').disabled = true;
  $('piisummary').textContent = 'scanning…';
  try {
    const r = await api('/api/pii', {
      method: 'POST',
      headers: {'content-type': 'application/json'},
      body: JSON.stringify({config: state.configPath || undefined, pdf, page: state.page, detector: $('piidetector').value, scan_source: 'reference'}),
    });
    const result = await r.json();
    state.piiSource = 'scan';
    state.piiCandidates = (result.data && result.data.candidates) || [];
    renderPii(result);
    result.warnings.forEach(toast);
  } catch (e) {
    state.piiSource = 'scan';
    state.piiCandidates = [];
    renderPii(null);
  } finally {
    $('piiscan').disabled = false;
  }
}
async function loadPiiQueue() {
  const out = $('piiqueue').value.trim();
  if (!out) { toast('enter a run output directory'); return; }
  $('piiloadqueue').disabled = true;
  $('piisummary').textContent = 'loading queue…';
  try {
    const r = await api('/api/pii/queue?out=' + enc(out));
    const rows = await r.json();
    if (!Array.isArray(rows)) throw new Error(rows.error || 'invalid queue');
    state.piiSource = 'queue';
    state.piiCandidates = rows;
    renderPii({data: {page: state.page}});
  } catch (e) {
    state.piiSource = 'queue';
    state.piiCandidates = [];
    renderPii(null);
  } finally {
    $('piiloadqueue').disabled = false;
  }
}
async function acceptPii() {
  const selected = Array.from(document.querySelectorAll('.piicb:checked'))
    .map(cb => state.piiCandidates[Number(cb.dataset.index)]);
  if (!selected.length) { toast('select candidates first'); return; }
  // Accepting writes the config on disk and reloads it; refuse while there
  // are unsaved edits so accepted fields cannot be overwritten.
  if (state.unsaved) { toast('save or discard config changes before accepting PII'); return; }
  // Queue rows carry the config that produced them.  A root queue can mix
  // runs and configs, so group before writing instead of assuming the active
  // config owns every row.
  const groups = new Map();
  for (const candidate of selected) {
    const config = candidate.config || state.configPath;
    if (!config) { toast('open the config that produced the run before accepting PII'); return; }
    const group = groups.get(config) || [];
    group.push(candidate);
    groups.set(config, group);
  }
  try {
    let added = 0;
    let skipped = 0;
    for (const [config, candidates] of groups) {
      const r = await api('/api/pii/accept', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({config, candidates}),
      });
      const result = await r.json();
      added += (result.fields || []).length;
      skipped += (result.skipped || []).length;
    }
    toast(`accepted ${added} field(s)` + (skipped ? `, ${skipped} duplicate(s) skipped` : '') + (groups.size > 1 ? ` into ${groups.size} configs` : ''));
    await loadConfig();
    if (state.piiSource === 'queue') {
      state.piiCandidates = state.piiCandidates.filter(c => !selected.includes(c));
      renderPii({data: {page: state.page}});
    } else {
      await scanPii();
    }
  } catch (e) {}
}
function setupPii() {
  $('piiqueue').value = state.lastRunDir || state.lastOut;
  $('piiscan').onclick = scanPii;
  $('piiloadqueue').onclick = loadPiiQueue;
  $('piiaccept').onclick = acceptPii;
}

$('img').onload = applyZoom;
$('pageinput').onchange = e => {
  // Field boxes are reference-page points. Previewing another page must not
  // rewrite reference.page (saveConfig would persist it), so pin the
  // annotator to the reference page.
  state.page = state.reference.page || 1;
  e.target.value = state.page;
  loadPage();
};
$('pdfselect').onchange = e => {
  const chosen = state.pdfs.find(p => p.path === e.target.value);
  state.reference.pdf = chosen ? (chosen.relative || chosen.path) : e.target.value;
  loadPage();
};
$('zoomfit').onclick = () => { state.zoomMode = 'fit'; applyZoom(); };
$('zoom11').onclick = () => { state.zoomMode = 1; applyZoom(); };
$('zoomin').onclick = () => { state.zoomMode = (state.zoomMode === 'fit' ? 1 : Math.min(4, state.zoomMode * 1.25)); applyZoom(); };
$('zoomout').onclick = () => { state.zoomMode = (state.zoomMode === 'fit' ? 1 : Math.max(0.25, state.zoomMode / 1.25)); applyZoom(); };
$('savebtn').onclick = saveConfig;
$('reloadbtn').onclick = loadConfig;
$('newbtn').onclick = openNewProject;
$('newcancel').onclick = () => { $('newdialog').style.display = 'none'; };
$('newcreate').onclick = createProject;
$('newpdf').oninput = () => fillNewDefaults($('newpdf').value);
$('newname').oninput = () => { $('newname').dataset.touched = '1'; };
$('newconfig').oninput = () => { $('newconfig').dataset.touched = '1'; };
$('addcenter').onclick = addCenterField;
$('sortfields').onclick = sortFields;
$('clearfields').onclick = () => { if (confirm('Clear all fields?')) { state.fields = []; state.selected = -1; markUnsaved(); renderFields(); draw(); } };

window.addEventListener('resize', applyZoom);

(async function() {
  setupTabs(); setupKeyboard();
  await loadConfig();
  await loadPdfs();
  setupRun(); setupReview(); setupPii();
  if (state.reference.pdf) loadPage();
})();
</script>
</body>
</html>
"""
