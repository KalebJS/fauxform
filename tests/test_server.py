"""Test 13: annotator server endpoints."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from formmask.config import load_config
from formmask.server import create_app


def test_api_page_returns_png(samples: Path) -> None:
    app = create_app(None)
    client = TestClient(app)
    r = client.get(
        "/api/page",
        params={"pdf": str(samples / "form4471c.pdf"), "page": 1, "dpi": 150},
    )
    assert r.status_code == 200
    assert r.headers.get("content-type") == "image/png"
    assert len(r.content) > 0


def test_api_config_writes_and_round_trips(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    doc = pymupdf.open()
    doc.new_page(width=612, height=792)
    doc.save(str(pdf))
    doc.close()

    app = create_app(None)
    client = TestClient(app)
    payload = {
        "version": 1,
        "name": "annotated",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "x",
                "page": 1,
                "kind": "text",
                "box": [220.0, 186.0, 420.0, 204.0],
                "generator": {"type": "digits"},
            }
        ],
    }
    r = client.post("/api/config", json=payload)
    assert r.status_code == 200

    yaml_path = tmp_path / "annotated.yaml"
    assert yaml_path.exists()
    cfg = load_config(yaml_path)
    assert cfg.fields[0].box == [220.0, 186.0, 420.0, 204.0]
    assert cfg.fields[0].name == "x"


def test_index_image_fills_pane_no_fixed_width(samples: Path) -> None:
    app = create_app(None)
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    html = r.text

    # Controls column is fixed at 280 px.
    assert '#right { width: 280px;' in html
    # Image fills its pane and is not constrained by object-fit / max-height.
    assert '#img { display: block; user-select: none; width: 100%; height: auto; }' in html
    assert 'object-fit' not in html
    # The generated <img> element itself carries no fixed pixel width.
    assert 'id="img"' in html
    img_tag = html[html.index('<img id="img"'):html.index('>', html.index('<img id="img"')) + 1]
    assert 'px' not in img_tag
    assert 'width:' not in img_tag
