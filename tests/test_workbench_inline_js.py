"""Exercise the inline workbench script under jsdom.

The workbench is one inline script, so a Python assertion on the HTML string
cannot catch payload regressions.  These tests run the served script in a real
DOM (via the SPA's jsdom dev dependency) and inspect what Save/Accept send.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from formmask_api import create_app

ROOT = Path(__file__).resolve().parents[1]
JSDOM_ROOT = ROOT / "apps" / "web" / "node_modules"

CONFIG = {
    "path": "/tmp/inline.yaml",
    "valid": True,
    "version": 1,
    "name": "inline",
    "reference": {"pdf": "form.pdf", "page": 1, "dpi": 150},
    "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
    "fields": [
        {
            "name": "holder",
            "page": 1,
            "kind": "text",
            "box": [10, 10, 100, 30],
            "anchor": {"patch": "anchors/holder.png", "search": [70, 105, 70, 20]},
            "generator": {"type": "person_name"},
        }
    ],
}

HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');

const html = fs.readFileSync(process.argv[2], 'utf8');
const config = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const events = { posts: [], projects: [], accepts: 0, acceptPayloads: [], piiScans: [], runBodies: [] };
let resolveSaved;
const saved = new Promise((resolve) => { resolveSaved = resolve; });

const fetchStub = async (url, opts = {}) => {
  const method = (opts.method || 'GET').toUpperCase();
  if (method === 'POST' && url.startsWith('/api/config')) {
    const body = JSON.parse(opts.body);
    events.posts.push(body);
    resolveSaved(body);
    return { ok: true, json: async () => ({ ok: true, path: config.path }) };
  }
  if (method === 'POST' && url === '/api/projects') {
    const body = JSON.parse(opts.body);
    events.projects.push(body);
    return { ok: true, json: async () => ({ ok: true, path: body.path || config.path }) };
  }
  if (url.startsWith('/api/config')) {
    return { ok: true, json: async () => config };
  }
  if (url.startsWith('/api/pdfs')) {
    return { ok: true, json: async () => [] };
  }
  if (url.startsWith('/api/pii/accept')) {
    const body = JSON.parse(opts.body);
    events.accepts += 1;
    events.acceptPayloads.push(body);
    return { ok: true, json: async () => ({ ok: true, path: body.config, fields: [], skipped: [] }) };
  }
  if (url === '/api/pii' && method === 'POST') {
    events.piiScans.push(JSON.parse(opts.body));
    return { ok: true, json: async () => ({ ok: true, data: { page: 1, candidates: [] }, warnings: [] }) };
  }
  if (url.startsWith('/api/manifest')) {
    return { ok: true, json: async () => ([{
      input: 'a.pdf', input_path: '/tmp/a.pdf', output: 'a.masked.pdf',
      run_id: 'run-1', page_count: 1,
      fields: [{ name: 'broken', page: 2, status: 'page-not-present',
        box_ref: [10, 20, 60, 40], box_target: null, box_source: [11, 21, 61, 41] }],
    }]) };
  }
  if (url === '/api/run' && method === 'POST') {
    events.runBodies.push(JSON.parse(opts.body));
    return { ok: true, json: async () => ({ job_id: 'job-run' }) };
  }
  if (url.startsWith('/api/run/')) {
    return { ok: true, json: async () => ({ state: 'needs-review', out: '/tmp/out',
      run_dir: '/tmp/out/run-1', docs: [{ input: 'a.pdf', status: 'error', fields: 0,
      warnings: ['boom'], elapsed_s: 0.1 }] }) };
  }
  return { ok: true, json: async () => ({}) };
};

const dom = new JSDOM(html, {
  url: 'http://127.0.0.1/',
  runScripts: 'dangerously',
  beforeParse(window) {
    window.fetch = fetchStub;
    window.confirm = () => true;
    window.alert = () => {};
    const ctx = new Proxy({}, {
      get: (_target, prop) => {
        if (prop === 'measureText') return () => ({ width: 0 });
        if (prop === 'canvas') return window.document.createElement('canvas');
        return () => {};
      },
      set: () => true,
    });
    window.HTMLCanvasElement.prototype.getContext = () => ctx;
  },
});
const { window } = dom;

const waitFor = async (fn, label) => {
  for (let i = 0; i < 200; i++) {
    try { if (fn()) return; } catch (err) {}
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  throw new Error('timeout: ' + label);
};

(async () => {
  await waitFor(() => window.eval('Boolean(state.rawConfig && state.rawConfig.name === "inline")'), 'load config');

  // Navigating pages must not rewrite reference.page, and Save must keep the
  // raw config's anchors while writing the edited fields.
  const input = window.document.getElementById('pageinput');
  input.value = '2';
  input.dispatchEvent(new window.Event('change'));
  window.eval('addCenterField()');
  window.eval('markUnsaved()');
  window.document.getElementById('savebtn').click();
  const payload = await Promise.race([
    saved,
    new Promise((_resolve, reject) => setTimeout(() => reject(new Error('save timeout')), 2500)),
  ]);
  await new Promise((resolve) => setTimeout(resolve, 50));

  // The run form must forward the verification policy flags.
  window.eval(`
    const runLabel = document.createElement('label');
    const runBox = document.createElement('input');
    runBox.type = 'checkbox'; runBox.className = 'runfile';
    runBox.value = encodeURIComponent('/tmp/in.pdf'); runBox.checked = true;
    runLabel.appendChild(runBox);
    document.getElementById('filelist').appendChild(runLabel);
    document.getElementById('allowunrecognized').checked = true;
    document.getElementById('requireregistration').checked = true;
    document.getElementById('requirepagetypes').checked = true;
  `);
  await window.eval('startRun()');

  // Accept is refused while the config has unsaved edits.
  window.eval(`
    state.piiCandidates = [{page: 1, text: 'a@b.c', pii_type: 'email',
      confidence: 0.9, box_ref: [1, 2, 3, 4]}];
    state.piiSource = 'scan';
    renderPii({data: {page: 1}});
    markUnsaved();
  `);
  const checkbox = window.document.querySelector('.piicb');
  checkbox.checked = true;
  window.eval('acceptPii()');
  await new Promise((resolve) => setTimeout(resolve, 100));
  const toast = window.document.getElementById('toastarea').textContent;
  const dirtyAccepts = events.accepts;

  window.eval('state.reference.pdf = "form.pdf"');
  await window.eval('scanPii()');

  // Queue rows from different runs must be written back to their own
  // configs, not all into the active config.
  window.eval(`
    markSaved();
    state.piiSource = 'queue';
    state.piiCandidates = [
      { page: 1, text: 'a@b.c', pii_type: 'email', confidence: 0.9,
        box_ref: [1, 2, 3, 4], config: '/tmp/a.yaml' },
      { page: 1, text: 'd@e.f', pii_type: 'email', confidence: 0.9,
        box_ref: [1, 2, 3, 4], config: '/tmp/b.yaml' },
    ];
    renderPii({ data: { page: 1 } });
    document.querySelectorAll('.piicb').forEach((cb) => { cb.checked = true; });
  `);
  await window.eval('acceptPii()');

  await window.eval('loadReview()');
  await waitFor(() => window.document.getElementById('reviewtable').textContent.includes('broken'), 'review rows');
  const reviewHtml = window.document.getElementById('reviewtable').innerHTML;

  window.eval('state.job = "job-1"');
  await window.eval('pollRun()');
  const poll = {
    status: window.document.getElementById('status').textContent,
    cancel: window.document.getElementById('cancelbtn').style.display,
    summary: window.document.getElementById('runsummary').textContent,
    lastRunDir: window.eval('state.lastRunDir'),
  };

  window.eval(`
    document.getElementById('newpdf').value = '/tmp/new.pdf';
    document.getElementById('newname').value = 'fresh';
    document.getElementById('newconfig').value = '/tmp/fresh.yaml';
  `);
  await window.eval('createProject()');

  console.log(JSON.stringify({ payload, accepts: events.accepts, dirtyAccepts, toast, poll,
    projects: events.projects,
    piiScans: events.piiScans, acceptPayloads: events.acceptPayloads,
    runBodies: events.runBodies, reviewHtml,
    reviewKey: window.eval('reviewKey("out", {input: "a.pdf"}, {page: 2, name: "holder"})') }));
  window.close();
})().catch((err) => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
"""


def _node_and_jsdom() -> tuple[str, str] | None:
    node = shutil.which("node")
    if node is None or not (JSDOM_ROOT / "jsdom").exists():
        return None
    return node, str(JSDOM_ROOT)


def _run_harness(tmp_path: Path, config: dict | None = None) -> dict:
    pair = _node_and_jsdom()
    if pair is None:
        pytest.skip("node and apps/web/node_modules/jsdom are required")
    node, jsdom_root = pair

    payload = config or CONFIG
    html = TestClient(create_app(None)).get("/").text
    html_path = tmp_path / "workbench.html"
    html_path.write_text(html, encoding="utf-8")
    config_path = tmp_path / "inline.json"
    config_path.write_text(json.dumps(payload), encoding="utf-8")
    script_path = tmp_path / "harness.js"
    script_path.write_text(HARNESS, encoding="utf-8")

    env = {**os.environ, "NODE_PATH": jsdom_root}
    proc = subprocess.run(
        [node, str(script_path), str(html_path), str(config_path)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_inline_save_keeps_anchors_and_reference_page(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)
    payload = result["payload"]

    assert payload["version"] == 1
    assert payload["reference"]["page"] == 1
    assert payload["name"] == "inline"
    assert payload["fields"][0]["anchor"] == {
        "patch": "anchors/holder.png",
        "search": [70, 105, 70, 20],
    }
    assert payload["fields"][0]["page"] == 1


def test_inline_defaults_do_not_rewrite_v1_page_or_dpi(tmp_path: Path) -> None:
    config = {
        "path": "/tmp/inline.yaml",
        "valid": True,
        "version": 1,
        "name": "inline",
        "reference": {"pdf": "form.pdf", "page": 2},
        "fields": [
            {
                "name": "holder",
                "kind": "text",
                "box": [10, 10, 100, 30],
                "generator": {"type": "person_name"},
            }
        ],
    }

    result = _run_harness(tmp_path, config=config)
    payload = result["payload"]

    assert payload["reference"]["page"] == 2
    assert payload["reference"]["dpi"] == 150
    assert payload["fields"][0]["page"] == 1
    assert payload["fields"][-1]["page"] == 1
    assert result["reviewKey"] == "formmask.reviewed.out.a.pdf.2.holder"


def test_inline_accept_pii_refuses_dirty_config(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)

    assert result["dirtyAccepts"] == 0
    assert "save or discard config changes before accepting PII" in result["toast"]


def test_inline_run_forwards_the_verification_policy_flags(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)

    assert len(result["runBodies"]) == 1
    body = result["runBodies"][0]
    assert body["inputs"] == ["/tmp/in.pdf"]
    assert body["allow_unrecognized"] is True
    assert body["require_registration"] is True
    assert body["require_page_types"] is True


def test_inline_pii_scan_uses_the_reference_frame(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)

    assert len(result["piiScans"]) == 1
    assert result["piiScans"][0]["scan_source"] == "reference"
    assert result["piiScans"][0]["pdf"] == "form.pdf"
    assert result["piiScans"][0]["page"] == 1


def test_inline_pii_accept_groups_candidates_by_config(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)

    payloads = result["acceptPayloads"]
    assert len(payloads) == 2
    assert {payload["config"] for payload in payloads} == {
        "/tmp/a.yaml",
        "/tmp/b.yaml",
    }
    assert all(len(payload["candidates"]) == 1 for payload in payloads)
    assert {payload["candidates"][0]["config"] for payload in payloads} == {
        "/tmp/a.yaml",
        "/tmp/b.yaml",
    }


def test_inline_review_skips_crops_for_missing_target_and_source_pages(
    tmp_path: Path,
) -> None:
    result = _run_harness(tmp_path)
    html = result["reviewHtml"]

    assert "no target box" in html
    assert "no source page" in html
    assert html.count("<img") == 0


def test_inline_new_project_uses_the_shared_endpoint(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)

    assert result["projects"] == [
        {"pdf": "/tmp/new.pdf", "name": "fresh", "path": "/tmp/fresh.yaml"}
    ]


def test_inline_poll_stops_on_needs_review(tmp_path: Path) -> None:
    result = _run_harness(tmp_path)
    poll = result["poll"]

    assert poll["status"] == "unsaved"
    assert poll["cancel"] == "none"
    assert "needs review" in poll["summary"]
    assert "Review results" in poll["summary"]
    assert poll["lastRunDir"] == "/tmp/out/run-1"
