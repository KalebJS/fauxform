"""FastAPI workbench UI for formmask."""

from __future__ import annotations

import io
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf
import yaml
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from PIL import Image

from formmask.config import load_config, save_config
from formmask.manifest import write_manifest
from formmask.runner import open_reference, resolve_inputs, run_batch

app = FastAPI()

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
#lightbox { position: fixed; inset: 0; background: rgba(0,0,0,0.85); display: none; align-items: center; justify-content: center; z-index: 200; flex-direction: column; padding: 20px; }
#lightbox img { max-width: 90%; max-height: 70%; background: #fff; }
#lightbox pre { background: #fff; padding: 10px; max-width: 80%; max-height: 25%; overflow: auto; font-size: 11px; margin-top: 10px; }
#lightbox .close { position: absolute; top: 10px; right: 16px; color: #fff; font-size: 24px; cursor: pointer; }
</style>
</head>
<body>
<div id="app">
  <header>
    <h1>formmask</h1>
    <input id="configpath" type="text" placeholder="no config loaded" title="config path">
    <button id="savebtn">Save</button>
    <button id="reloadbtn">Reload</button>
    <span id="status">idle</span>
    <span id="readout">Box (pt): —</span>
  </header>
  <div id="main">
    <div id="left">
      <div id="toolbar">
        <select id="pdfselect"></select>
        <input id="pageinput" type="number" value="1" min="1">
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
      </div>
      <div id="content-fields" class="tabcontent active">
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
  defaults: {search_radius: 60, min_anchor_score: 0.72, font_family: 'auto'},
  fields: [],
  pdfs: [],
  selected: -1,
  zoomMode: 'fit',
  page: 1,
  unsaved: false,
  job: null,
  lastOut: localStorage.getItem('formmask.lastOut') || './out',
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
function markUnsaved() { state.unsaved = true; setStatus('unsaved'); $('savebtn').disabled = false; }
function markSaved() { state.unsaved = false; setStatus('ok'); $('savebtn').disabled = true; }

function enc(s) { return encodeURIComponent(s); }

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
    const r = await api('/api/config');
    const cfg = await r.json();
    state.configPath = cfg.path || '';
    state.name = cfg.name || 'untitled';
    state.reference = cfg.reference || {pdf:'',page:1,dpi:150};
    state.defaults = cfg.defaults || {search_radius:60,min_anchor_score:0.72,font_family:'auto'};
    state.fields = (cfg.fields || []).map(f => ({verify:true, erase_graphics:'bands', page: state.reference.page, ...f}));
    state.page = state.reference.page;
    $('configpath').value = state.configPath;
    $('pageinput').value = state.page;
    state.selected = -1;
    renderFields();
    markSaved();
    loadPage();
  } catch (e) { toast('no config loaded'); setStatus('idle'); }
}

async function loadPdfs() {
  const r = await api('/api/pdfs');
  state.pdfs = await r.json();
  const sel = $('pdfselect'); sel.innerHTML = '';
  state.pdfs.forEach(p => {
    const o = document.createElement('option'); o.value = p.path; o.textContent = p.name;
    if (p.path === state.reference.pdf || p.name === (state.reference.pdf || '').split('/').pop()) o.selected = true;
    sel.appendChild(o);
  });
  if (!sel.value && state.pdfs.length) sel.selectedIndex = 0;
  if (sel.value && !state.reference.pdf) { state.reference.pdf = sel.value; }
}

function loadPage() {
  if (!state.reference.pdf) return;
  const img = $('img');
  img.src = `/api/page?pdf=${enc(state.reference.pdf)}&page=${state.page}&dpi=${state.reference.dpi}`;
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
      mode = 'resize'; startPt = pt; return;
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
      state.fields.push({name: `field_${state.fields.length + 1}`, page: state.page, kind: 'text', generator: {type: 'person_name'}, verify: true, erase_graphics: 'bands', box: currentBox});
      state.selected = state.fields.length - 1;
      markUnsaved(); renderFields();
    }
  }
  mode = null; startPt = null; startBox = null; currentBox = null; draw();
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
    html += `<label>separator</label><input value="${f.generator.separator||'auto'}" onchange="updateGen(${i},'separator',this.value)">`;
    html += `<label>groups</label><input value="${(f.generator.groups||[]).join(' ')}" onchange="updateGen(${i},'groups',this.value.split(' ').filter(Boolean).map(Number))">`;
  } else if (t === 'date') {
    html += `<label>format</label><input value="${f.generator.format||'auto'}" onchange="updateGen(${i},'format',this.value)">`;
    html += `<label>min_age</label><input type=\"number\" value="${f.generator.min_age||18}" onchange="updateGen(${i},'min_age',Number(this.value))">`;
    html += `<label>max_age</label><input type=\"number\" value="${f.generator.max_age||90}" onchange="updateGen(${i},'max_age',Number(this.value))">`;
  } else if (t === 'pick') {
    html += `<label>choices (comma separated)</label><input value="${(f.generator.choices||[]).join(', ')}" onchange="updateGen(${i},'choices',this.value.split(',').map(s=>s.trim()))">`;
  } else if (t === 'constant') {
    html += `<label>value</label><input value="${f.generator.value||''}" onchange="updateGen(${i},'value',this.value)">`;
  } else if (t === 'overlay_image' || f.kind === 'overlay_image') {
    html += `<label>image path</label><input value="${f.generator.image||''}" onchange="updateGen(${i},'image',this.value)">`;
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
    d.innerHTML = `<input value="${f.name}" onchange="updateField(${i},'name',this.value)">` +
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
  state.fields.push({name: `field_${state.fields.length+1}`, page: state.page, kind: 'text', generator: {type:'person_name'}, verify:true, erase_graphics:'bands', box: [cx-40, cy-10, cx+40, cy+10]});
  markUnsaved(); renderFields(); draw();
}
function sortFields() {
  state.fields.sort((a,b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
  markUnsaved(); renderFields();
}

async function saveConfig() {
  const path = $('configpath').value || state.configPath;
  if (!path) { toast('no config path'); return; }
  const payload = {
    version: 1,
    name: state.name,
    reference: state.reference,
    defaults: state.defaults,
    fields: state.fields.map(f => {
      const out = {name: f.name, page: f.page, kind: f.kind, box: f.box, generator: f.generator, verify: f.verify};
      if (f.kind === 'region') out.erase_graphics = f.erase_graphics || 'bands';
      return out;
    })
  };
  setStatus('saving');
  try {
    const r = await api('/api/config' + (path ? `?path=${enc(path)}` : ''), {method: 'POST', headers: {'content-type':'application/json'}, body: JSON.stringify(payload)});
    const j = await r.json();
    state.configPath = j.path; $('configpath').value = j.path;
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
    lbl.innerHTML = `<input type="checkbox" class="runfile" value="${enc(f.path)}" ${isRef?'checked':''}> ${f.name}`;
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
  if (!inputs.length) { toast('no inputs selected'); return; }
  try {
    const r = await api('/api/run', {method: 'POST', headers: {'content-type':'application/json'}, body: JSON.stringify({inputs, seed, out})});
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
    if (j.state === 'done' || j.state === 'error') {
      clearInterval(pollTimer); pollTimer = null; $('cancelbtn').style.display = 'none';
      setStatus(j.state === 'error' ? 'error' : 'ok');
      const total = j.docs.length;
      const done = j.docs.filter(d => d.status === 'done').length;
      const warns = j.docs.reduce((a,d) => a + (d.warnings||[]).length, 0);
      $('runsummary').innerHTML = `${done}/${total} documents, ${warns} warnings <button id="reviewbtn">Review results →</button>`;
      $('reviewbtn').onclick = () => { $('reviewout').value = j.out; loadReview(); switchTab('review'); };
    }
  } catch (e) {}
}
function renderRunTable(j) {
  const t = $('runtable');
  if (!t.rows.length) t.innerHTML = '<tr><th>input</th><th>status</th><th>fields</th><th>elapsed</th></tr>';
  j.docs.forEach((d, i) => {
    let row = t.rows[i + 1];
    if (!row) { row = t.insertRow(); }
    row.innerHTML = `<td>${d.input}</td><td><span class="badge ${d.status}">${d.status}</span>${d.error?` <details><summary>error</summary>${d.error}</details>`:''}</td><td>${d.fields}</td><td>${(d.elapsed_s||0).toFixed(1)}s</td>`;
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
function reviewKey(out, doc, field) { return `formmask.reviewed.${out}.${doc}.${field}`; }
function isReviewed(out, doc, field) { return localStorage.getItem(reviewKey(out, doc, field)) === '1'; }
function setReviewed(out, doc, field, val) { localStorage.setItem(reviewKey(out, doc, field), val ? '1' : ''); updateReviewCounter(); filterReview(); }
function updateReviewCounter() {
  const out = $('reviewout').value;
  let rev = 0;
  reviewRecords.forEach(rec => rec.fields.forEach(f => { if (isReviewed(out, rec.input, f.name)) rev++; }));
  $('reviewcounter').textContent = `${rev} / ${reviewRecords.reduce((a,r)=>a+r.fields.length,0)} reviewed`;
}
function filterReview() {
  const hide = $('hidereviewed').checked;
  const out = $('reviewout').value;
  document.querySelectorAll('#reviewtable tbody tr').forEach(tr => {
    const doc = tr.dataset.doc; const fld = tr.dataset.field;
    tr.style.display = (hide && isReviewed(out, doc, fld)) ? 'none' : '';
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
      rec.fields.forEach(f => {
        const box = (f.box_target || f.box_ref || []).join(',');
        const before = `/api/crop?pdf=${enc(rec.input_path || '')}&page=${f.page}&box=${box}&dpi=200&pad=4`;
        const after = `/api/crop?pdf=${enc(out + '/' + rec.output)}&page=${f.page}&box=${box}&dpi=200&pad=4`;
        const oldt = (f.old_text||'').replace(/</g,'&lt;');
        const newt = (f.new_text||'').replace(/</g,'&lt;');
        html += `<tr data-doc="${rec.input}" data-field="${f.name}"><td><input type="checkbox" ${isReviewed(out,rec.input,f.name)?'checked':''} onchange="setReviewed('${out}','${rec.input}','${f.name}',this.checked)"></td><td>${rec.input}</td><td>${f.name}</td><td><img src="${before}" onclick="showLightbox('${before}',${JSON.stringify(f).replace(/"/g,'&quot;')})"></td><td><img src="${after}" onclick="showLightbox('${after}',${JSON.stringify(f).replace(/"/g,'&quot;')})"></td><td>${oldt} → ${newt}</td></tr>`;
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
  $('reviewout').value = state.lastOut;
  $('reviewload').onclick = loadReview;
  $('hidereviewed').onchange = filterReview;
  $('lightboxclose').onclick = () => $('lightbox').style.display = 'none';
  $('lightbox').onclick = e => { if (e.target.id === 'lightbox') $('lightbox').style.display = 'none'; };
}

$('img').onload = applyZoom;
$('pageinput').onchange = e => { state.page = Number(e.target.value) || 1; state.reference.page = state.page; loadPage(); };
$('pdfselect').onchange = e => { state.reference.pdf = e.target.value; loadPage(); };
$('zoomfit').onclick = () => { state.zoomMode = 'fit'; applyZoom(); };
$('zoom11').onclick = () => { state.zoomMode = 1; applyZoom(); };
$('zoomin').onclick = () => { state.zoomMode = (state.zoomMode === 'fit' ? 1 : Math.min(4, state.zoomMode * 1.25)); applyZoom(); };
$('zoomout').onclick = () => { state.zoomMode = (state.zoomMode === 'fit' ? 1 : Math.max(0.25, state.zoomMode / 1.25)); applyZoom(); };
$('savebtn').onclick = saveConfig;
$('reloadbtn').onclick = loadConfig;
$('addcenter').onclick = addCenterField;
$('sortfields').onclick = sortFields;
$('clearfields').onclick = () => { if (confirm('Clear all fields?')) { state.fields = []; state.selected = -1; markUnsaved(); renderFields(); draw(); } };

window.addEventListener('resize', applyZoom);

(async function() {
  setupTabs(); setupKeyboard();
  await loadConfig();
  await loadPdfs();
  setupRun(); setupReview();
  if (state.reference.pdf) loadPage();
})();
</script>
</body>
</html>
"""


@dataclass
class Job:
    id: str
    state: str
    out: str
    started: float
    docs: list[dict[str, Any]]
    error: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


JOBS: dict[str, Job] = {}


def _pdf_candidates(dir_: str | None, config_pdf: Path | None) -> list[dict[str, str]]:
    candidates: list[Path] = []
    if dir_:
        d = Path(dir_)
        if d.exists() and d.is_dir():
            for p in sorted(d.glob("*.pdf")):
                if not p.name.lower().endswith(".masked.pdf"):
                    candidates.append(p)
    else:
        if config_pdf:
            d = config_pdf.parent
            if d.exists():
                for p in sorted(d.glob("*.pdf")):
                    candidates.append(p)
        samples = Path("samples")
        if samples.exists():
            for p in sorted(samples.rglob("*.pdf")):
                candidates.append(p)
    seen = set()
    out = []
    for p in candidates:
        key = str(p.resolve())
        if key not in seen and not p.name.lower().endswith(".masked.pdf"):
            seen.add(key)
            out.append({"path": key, "name": p.name})
    return out


def _parse_box(box: str) -> list[float]:
    parts = box.split(",")
    if len(parts) != 4:
        raise ValueError("box must be x0,y0,x1,y1")
    return [float(x) for x in parts]


def _load_config_for_app(config_path: Path | None) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "version": 1,
        "name": "untitled",
        "reference": {"pdf": "", "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [],
    }
    if config_path and config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
        if isinstance(loaded, dict):
            raw.update(loaded)
    return raw


def create_app(config_path: Path | None = None) -> FastAPI:
    app = FastAPI()
    app.state.config_path = config_path
    app.state.config_dir = config_path.parent if config_path else Path.cwd()

    @app.exception_handler(Exception)
    def all_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML

    @app.get("/api/pdfs")
    def pdfs(dir_: str | None = Query(None, alias="dir")) -> list[dict[str, str]]:
        config_pdf: Path | None = None
        if app.state.config_path and app.state.config_path.exists():
            try:
                raw = _load_config_for_app(app.state.config_path)
                config_pdf = Path(raw.get("reference", {}).get("pdf", "")).resolve()
            except Exception:
                config_pdf = None
        return _pdf_candidates(dir_, config_pdf)

    @app.get("/api/page")
    def page(
        pdf: str = Query(...),
        page: int = Query(1),
        dpi: int = Query(150),
    ) -> Response:
        doc = pymupdf.open(pdf)
        try:
            p = doc[page - 1]
            pix = p.get_pixmap(dpi=dpi)
            bio = io.BytesIO()
            Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
            return Response(content=bio.getvalue(), media_type="image/png")
        finally:
            doc.close()

    @app.get("/api/crop")
    def crop(
        pdf: str = Query(...),
        page: int = Query(1),
        box: str = Query(...),
        dpi: int = Query(200),
        pad: int = Query(4),
    ) -> Response:
        doc = pymupdf.open(pdf)
        try:
            p = doc[page - 1]
            x0, y0, x1, y1 = _parse_box(box)
            rect = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad) & p.rect
            if rect.is_empty:
                rect = p.rect
            pix = p.get_pixmap(dpi=dpi, clip=rect)
            bio = io.BytesIO()
            Image.frombytes("RGB", [pix.width, pix.height], pix.samples).save(bio, format="PNG")
            return Response(content=bio.getvalue(), media_type="image/png")
        finally:
            doc.close()

    @app.get("/api/config")
    def get_config() -> dict[str, Any]:
        raw = _load_config_for_app(app.state.config_path)
        return {"path": str(app.state.config_path) if app.state.config_path else None, **raw}

    @app.post("/api/config")
    def post_config(
        raw: dict[str, Any],
        path: str | None = Query(None),
    ) -> JSONResponse:
        target = None
        if path:
            target = Path(path)
        elif app.state.config_path:
            target = app.state.config_path
        else:
            pdf = raw.get("reference", {}).get("pdf", "")
            if pdf:
                target = Path(pdf).parent / "annotated.yaml"
        if target is None:
            return JSONResponse(status_code=400, content={"ok": False, "error": "no config path"})

        target.parent.mkdir(parents=True, exist_ok=True)
        raw_copy = dict(raw)
        raw_copy.pop("path", None)
        for f in raw_copy.get("fields", []):
            gen = f.get("generator")
            if isinstance(gen, str):
                f["generator"] = {"type": gen}

        tmp = target.parent / f".formmask-{target.name}.tmp"
        try:
            save_config(tmp, raw_copy)
            load_config(tmp)
            tmp.replace(target)
        except Exception as exc:
            if tmp.exists():
                tmp.unlink()
            return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

        app.state.config_path = target
        app.state.config_dir = target.parent
        return JSONResponse(content={"ok": True, "path": str(target)})

    @app.post("/api/run")
    def run_job(
        body: dict[str, Any],
    ) -> JSONResponse:
        if not app.state.config_path or not app.state.config_path.exists():
            return JSONResponse(status_code=400, content={"ok": False, "error": "no config loaded"})
        config = load_config(app.state.config_path)
        if not config.fields:
            return JSONResponse(status_code=400, content={"ok": False, "error": "no fields defined"})
        inputs = body.get("inputs", [])
        if not inputs:
            return JSONResponse(status_code=400, content={"ok": False, "error": "no inputs"})
        seed = body.get("seed", 1)
        out = body.get("out", "./out")
        out_dir = Path(out)
        input_paths = [Path(p) for p in inputs]

        job_id = str(uuid.uuid4())[:12]
        docs = [
            {"input": p.name, "status": "queued", "fields": 0, "warnings": [], "elapsed_s": 0.0}
            for p in input_paths
        ]
        job = Job(id=job_id, state="running", out=out, started=time.time(), docs=docs)
        JOBS[job_id] = job

        def worker() -> None:
            try:
                def started(i: int, inp: Path) -> None:
                    job.docs[i]["status"] = "running"

                def progress(data: dict[str, Any]) -> None:
                    rec = data["record"]
                    i = data["index"]
                    job.docs[i]["status"] = rec.get("status", "done")
                    job.docs[i]["fields"] = len(rec.get("fields", []))
                    job.docs[i]["warnings"] = rec.get("warnings", [])
                    job.docs[i]["error"] = rec.get("error")
                    job.docs[i]["elapsed_s"] = rec.get("elapsed_s", 0.0)

                records = run_batch(
                    config,
                    app.state.config_dir,
                    input_paths,
                    out_dir,
                    seed,
                    progress=progress,
                    started=started,
                    is_cancelled=lambda: job.cancel_event.is_set(),
                )
                by_name = {pp.name: str(pp.resolve()) for pp in input_paths}
                for rec in records:
                    rec["input_path"] = by_name.get(rec["input"], str(Path(rec["input"]).resolve()))
                write_manifest(records, out_dir)
                job.state = "done"
            except Exception as exc:
                job.state = "error"
                job.error = f"{type(exc).__name__}: {exc}"

        job.thread = threading.Thread(target=worker, daemon=True)
        job.thread.start()
        return JSONResponse(content={"job_id": job_id})

    @app.get("/api/run/{job_id}")
    def get_job(job_id: str) -> JSONResponse:
        job = JOBS.get(job_id)
        if not job:
            return JSONResponse(status_code=404, content={"ok": False, "error": "job not found"})
        return JSONResponse(
            content={
                "state": job.state,
                "out": job.out,
                "started": job.started,
                "docs": job.docs,
                "error": job.error,
            }
        )

    @app.post("/api/job/{job_id}/cancel")
    def cancel_job(job_id: str) -> JSONResponse:
        job = JOBS.get(job_id)
        if not job:
            return JSONResponse(status_code=404, content={"ok": False, "error": "job not found"})
        job.cancel_event.set()
        return JSONResponse(content={"ok": True})

    @app.get("/api/manifest")
    def manifest(out: str = Query(...)) -> JSONResponse:
        out_dir = Path(out)
        path = out_dir / "manifest.jsonl"
        records = []
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
        return JSONResponse(content=records)

    return app
