"""The live multi-page pipeline inspector page."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from formmask_api import create_app


def test_pipeline_inspector_serves_self_contained_page() -> None:
    client = TestClient(create_app(None))
    response = client.get("/pipeline")
    assert response.status_code == 200
    html = response.text

    for required in (
        'id="inputselect"',
        'id="outdir"',
        'id="runbtn"',
        'id="loadbtn"',
        'id="doclist"',
        'id="pagelist"',
        'id="beforeimg"',
        'id="afterimg"',
        'id="fieldtable"',
        'id="rawjson"',
    ):
        assert required in html

    assert "/api/run" in html
    assert "/api/manifest" in html
    assert "/api/page" in html
    assert "http://" not in html
    assert "https://" not in html


def test_workbench_links_to_pipeline_inspector() -> None:
    client = TestClient(create_app(None))
    html = client.get("/").text
    assert 'href="/pipeline"' in html


def test_pipeline_inspector_javascript_parses(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")

    client = TestClient(create_app(None))
    html = client.get("/pipeline").text
    script = html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    path = tmp_path / "pipeline.js"
    path.write_text(script, encoding="utf-8")
    proc = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[:2000]
