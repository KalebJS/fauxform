"""Tests for the formmask workbench UI and API."""

from __future__ import annotations

import time
from pathlib import Path

import pymupdf
import pytest
import yaml
from fastapi.testclient import TestClient

from formmask_api import create_app


def _make_text_pdf(path: Path, text: str = "Alice Smith") -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), text, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_index_returns_workbench_html() -> None:
    app = create_app(None)
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    for required in (
        'id="doc"',
        'id="canvas"',
        'id="tab-fields"',
        'id="tab-run"',
        'id="tab-review"',
        'id="newbtn"',
        'id="newdialog"',
        'id="runbtn"',
        'id="allowunrecognized"',
        'id="requireregistration"',
        'id="requirepagetypes"',
        'id="reviewtable"',
    ):
        assert required in html
    assert "http://" not in html
    assert "https://" not in html


def test_api_pdfs_excludes_masked(tmp_path: Path) -> None:
    (tmp_path / "a.pdf").write_text("a")
    (tmp_path / "b.masked.pdf").write_text("b")
    (tmp_path / "c.pdf").write_text("c")

    app = create_app(None)
    client = TestClient(app)
    r = client.get("/api/pdfs", params={"dir": str(tmp_path)})
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 2
    assert all(not p["name"].endswith(".masked.pdf") for p in data)


def test_api_pdfinfo_reports_page_geometry(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    _make_text_pdf(pdf)

    client = TestClient(create_app(None))
    r = client.get("/api/pdfinfo", params={"pdf": str(pdf)})
    assert r.status_code == 200
    body = r.json()
    assert body["page_count"] == 1
    page = body["pages"][0]
    assert page["page"] == 1
    assert page["width_pt"] == 612.0
    assert page["height_pt"] == 792.0

    missing = client.get("/api/pdfinfo", params={"pdf": str(tmp_path / "nope.pdf")})
    assert missing.status_code == 400
    assert missing.json()["ok"] is False

    broken = tmp_path / "broken.pdf"
    broken.write_text("not a pdf", encoding="utf-8")
    bad = client.get("/api/pdfinfo", params={"pdf": str(broken)})
    assert bad.status_code == 400
    assert bad.json()["ok"] is False


def test_api_config_read_does_not_switch_active_path(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)

    def write_config(name: str) -> Path:
        path = tmp_path / f"{name}.yaml"
        path.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "name": name,
                    "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
                    "defaults": {},
                    "fields": [],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        return path

    first = write_config("first")
    second = write_config("second")
    client = TestClient(create_app(first))

    body = client.get("/api/config").json()
    assert body["name"] == "first"
    assert body["valid"] is True

    r = client.get("/api/config", params={"path": str(second)})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "second"
    assert body["path"] == str(second)
    assert body["valid"] is True

    # Reading a config is side-effect free: one tab opening a path must not
    # repoint the active config for every other caller.
    assert client.get("/api/config").json()["name"] == "first"

    missing = client.get("/api/config", params={"path": str(tmp_path / "missing.yaml")})
    assert missing.status_code == 400
    assert missing.json()["ok"] is False


def test_api_config_reports_validation_errors(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    path = tmp_path / "bad.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "name": "bad",
                "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
                "fields": [
                    {
                        "name": "broken",
                        "page": 1,
                        "kind": "nonsense",
                        "box": [0, 0, 10, 10],
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    body = TestClient(create_app(path)).get("/api/config").json()
    assert body["valid"] is False
    assert "kind" in body["validation_error"]

    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("fields: [", encoding="utf-8")
    bad = TestClient(create_app(None)).get(
        "/api/config", params={"path": str(malformed)}
    )
    assert bad.status_code == 400
    assert bad.json()["ok"] is False


def test_api_page_returns_png_scaled_by_dpi(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    _make_text_pdf(pdf)

    app = create_app(None)
    client = TestClient(app)
    r150 = client.get("/api/page", params={"pdf": str(pdf), "page": 1, "dpi": 150})
    r300 = client.get("/api/page", params={"pdf": str(pdf), "page": 1, "dpi": 300})
    assert r150.status_code == 200
    assert r300.status_code == 200
    assert r150.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert r300.content.startswith(b"\x89PNG\r\n\x1a\n")

    import io

    from PIL import Image

    w150 = Image.open(io.BytesIO(r150.content)).width
    w300 = Image.open(io.BytesIO(r300.content)).width
    assert w300 == w150 * 2


def test_api_page_and_crop_reject_out_of_range_pages(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    _make_text_pdf(pdf)
    client = TestClient(create_app(None))

    for page in (0, -1, 99):
        r = client.get("/api/page", params={"pdf": str(pdf), "page": page})
        assert r.status_code == 400, r.text
        assert "out of range" in r.json()["detail"]

        r = client.get(
            "/api/crop",
            params={"pdf": str(pdf), "page": page, "box": "1,1,40,40"},
        )
        assert r.status_code == 400, r.text
        assert "out of range" in r.json()["detail"]


def test_api_crop_clamps_to_page_edge(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    _make_text_pdf(pdf)

    app = create_app(None)
    client = TestClient(app)
    # box near top-left corner with padding that would go outside the page
    r = client.get(
        "/api/crop",
        params={"pdf": str(pdf), "page": 1, "box": "1,1,40,40", "dpi": 200, "pad": 8},
    )
    assert r.status_code == 200
    assert r.content.startswith(b"\x89PNG\r\n\x1a\n")

    import io

    from PIL import Image

    img = Image.open(io.BytesIO(r.content))
    assert img.width > 0 and img.height > 0


def test_api_config_round_trips_and_validates(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf, "Old Name")

    app = create_app(None)
    client = TestClient(app)

    r = client.get("/api/config")
    assert r.status_code == 200
    cfg = r.json()
    # No active config: the UI must show the new-project flow, not an
    # invented "untitled" config that cannot be saved.
    assert cfg["path"] is None
    assert cfg["valid"] is True
    assert "fields" not in cfg

    payload = {
        "version": 1,
        "name": "roundtrip",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "name_field",
                "page": 1,
                "kind": "text",
                "box": [190.0, 185.0, 280.0, 210.0],
                "generator": {"type": "person_name"},
            }
        ],
    }
    r = client.post("/api/config", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is True
    assert body.get("path")

    yaml_path = Path(body["path"])
    assert yaml_path.exists()
    loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    assert any(f["name"] == "name_field" for f in loaded["fields"])

    bad = dict(payload)
    bad["fields"].append({"name": "bad", "page": 1, "kind": "bogus", "box": [0, 0, 1, 1], "generator": {"type": "blank"}})
    r = client.post("/api/config", json=bad)
    assert r.status_code == 400
    assert r.json().get("ok") is False


def test_api_run_batch_masks_pdf(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf, "Alice Smith")

    payload = {
        "version": 1,
        "name": "runtest",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "name_field",
                "page": 1,
                "kind": "text",
                "box": [190.0, 185.0, 280.0, 210.0],
                "generator": {"type": "person_name"},
            }
        ],
    }
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    app = create_app(yaml_path)
    client = TestClient(app)

    out_dir = tmp_path / "out"
    r = client.post("/api/run", json={"inputs": [str(pdf)], "seed": 4, "out": str(out_dir)})
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    state = "running"
    deadline = time.time() + 60
    body = {}
    while state in ("running", "queued") and time.time() < deadline:
        r = client.get(f"/api/run/{job_id}")
        assert r.status_code == 200
        body = r.json()
        state = body["state"]
        time.sleep(0.2)

    assert state == "done", body.get("error")
    assert len(body["docs"]) == 1
    assert body["docs"][0]["fields"] >= 1

    masked = out_dir / "form.masked.pdf"
    assert masked.exists()
    doc = pymupdf.open(str(masked))
    text = doc[0].get_text()
    doc.close()
    assert "Alice Smith" not in text


def test_removed_pipeline_and_stage_routes_are_gone() -> None:
    client = TestClient(create_app(None))
    assert client.get("/pipeline").status_code == 404
    assert client.get("/api/stages").status_code == 404
    assert client.post("/api/stage/inspect", json={}).status_code == 404
    assert 'href="/pipeline"' not in client.get("/").text


def test_coordinate_conversion_round_trips_within_half_point() -> None:
    """Verify the JS coordinate formula by reproducing it in Python.

    A page 612 x 792 pt rendered at 150 dpi has natural image pixels
    proportional to dpi. When displayed at 600 css-px wide, a css point
    200 px from the image top-left must map back to the same point
    within 0.5 pt.
    """
    page_w_pt = 612.0
    page_h_pt = 792.0
    dpi = 150
    natural_w = page_w_pt * dpi / 72.0
    natural_h = page_h_pt * dpi / 72.0
    disp_w = 600.0
    disp_h = disp_w * natural_h / natural_w
    sx = natural_w / disp_w
    sy = natural_h / disp_h

    css_rel = [200.0, 100.0]
    pt = [css_rel[0] * sx * 72.0 / dpi, css_rel[1] * sy * 72.0 / dpi]
    css_back = [pt[0] * dpi / 72.0 / sx, pt[1] * dpi / 72.0 / sy]

    assert max(abs(css_back[i] - css_rel[i]) for i in range(2)) < 0.01
    # Sanity: a 100 x 100 css-px drawn box is the expected size in points.
    assert abs((100.0 * sx * 72.0 / dpi) - 100.0 * page_w_pt / disp_w) < 0.01


def test_api_run_rejects_empty_fields(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf, "x")

    payload = {
        "version": 1,
        "name": "empty",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [],
    }
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    app = create_app(yaml_path)
    client = TestClient(app)
    r = client.post("/api/run", json={"inputs": [str(pdf)], "seed": 1, "out": str(tmp_path / "out")})
    assert r.status_code == 400
    assert r.json().get("ok") is False


def test_served_javascript_parses(tmp_path: Path) -> None:
    """The UI is one inline script; a syntax error leaves every button dead.

    This exact failure shipped once: an over-escaped regex produced a broken
    literal, every pytest test passed because they only inspected HTML ids,
    and the page rendered with no working JS at all.
    """
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")

    client = TestClient(create_app(None))
    html = client.get("/").text
    script = html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    js = tmp_path / "workbench.js"
    js.write_text(script, encoding="utf-8")
    proc = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[:2000]


def test_workbench_script_handles_cancel_and_sort_selection() -> None:
    html = TestClient(create_app(None)).get("/").text

    assert "addEventListener('pointercancel'" in html
    assert "state.fields[state.selected].box = [...startBox];" in html
    assert "state.selected = selected ? state.fields.indexOf(selected) : -1;" in html


def test_manifest_records_absolute_input_path_and_crop_loads(tmp_path: Path) -> None:
    """Review crops need the real input path, not out_dir/name."""
    pdf = tmp_path / "incoming.pdf"
    _make_text_pdf(pdf, "Alice Smith")

    payload = {
        "version": 1,
        "name": "pathtest",
        "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
        "defaults": {"search_radius": 60, "min_anchor_score": 0.72, "font_family": "auto"},
        "fields": [
            {
                "name": "name_field",
                "page": 1,
                "kind": "text",
                "box": [190.0, 185.0, 280.0, 210.0],
                "generator": {"type": "person_name"},
            }
        ],
    }
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump(payload), encoding="utf-8")

    client = TestClient(create_app(cfg))
    out_dir = tmp_path / "out"
    job_id = client.post(
        "/api/run", json={"inputs": [str(pdf)], "seed": 2, "out": str(out_dir)}
    ).json()["job_id"]

    deadline = time.time() + 60
    state = "running"
    while state in ("running", "queued") and time.time() < deadline:
        state = client.get(f"/api/run/{job_id}").json()["state"]
        time.sleep(0.2)
    assert state == "done"

    records = client.get("/api/manifest", params={"out": str(out_dir)}).json()
    rows = records["docs"] if isinstance(records, dict) else records
    assert rows, records
    rec = rows[0]
    assert Path(rec["input_path"]).is_absolute()
    assert Path(rec["input_path"]).resolve() == pdf.resolve()

    fld = rec["fields"][0]
    box = ",".join(str(v) for v in fld.get("box_source", fld["box_target"]))
    crop = client.get(
        "/api/crop",
        params={"pdf": rec["input_path"], "page": 1, "box": box, "dpi": 200, "pad": 4},
    )
    assert crop.status_code == 200
    assert crop.headers["content-type"] == "image/png"
    assert crop.content[:4] == b"\x89PNG"


def test_inline_workbench_carries_raw_config_and_blocks_v2_save() -> None:
    html = TestClient(create_app(None)).get("/").text
    assert "state.rawConfig" in html
    assert "state.isV2" in html
    assert 'id="v2note"' in html


def test_api_config_post_preserves_v2_keys(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    config_path = tmp_path / "v2.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "v2",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "recognition": {"ocr": "never", "rules": []},
                "preprocess": {"deskew": "off", "crop": "off"},
                "custom": {"keep": True},
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    client = TestClient(create_app(config_path))
    body = client.get("/api/config").json()
    body["fields"] = [
        {
            "name": "holder",
            "page_type": "page_1",
            "kind": "text",
            "box": [10, 10, 100, 30],
            "generator": {"type": "person_name"},
            "source": "auto_pii",
            "pii_type": "person",
            "confidence": 0.8,
            "font_size_pt": 11.5,
        }
    ]
    body["custom"] = {"keep": True}
    response = client.post("/api/config", json=body)
    assert response.status_code == 200, response.text

    saved = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert saved["version"] == 2
    assert saved["reference"]["pages"] == {"page_1": 1}
    assert saved["recognition"] == {"ocr": "never", "rules": []}
    assert saved["preprocess"] == {"deskew": "off", "crop": "off"}
    assert saved["custom"] == {"keep": True}
    assert saved["fields"][0]["page_type"] == "page_1"
    assert saved["fields"][0]["source"] == "auto_pii"
    assert saved["fields"][0]["font_size_pt"] == 11.5


def test_v2_reference_change_saves_and_validates(tmp_path: Path) -> None:
    pdf = tmp_path / "statement.pdf"
    replacement = tmp_path / "replacement.pdf"
    for path in (pdf, replacement):
        doc = pymupdf.open()
        doc.new_page(width=612, height=792)
        doc.new_page(width=612, height=792)
        doc.save(str(path))
        doc.close()

    config_path = tmp_path / "v2.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "statement",
                "reference": {
                    "pdf": str(pdf),
                    "dpi": 150,
                    "pages": {"summary": 1, "detail": 2},
                },
                "recognition": {"ocr": "never", "rules": []},
                "preprocess": {"deskew": "off", "crop": "off"},
                "fields": [
                    {
                        "name": "holder",
                        "page_type": "summary",
                        "kind": "text",
                        "box": [10, 10, 100, 30],
                        "generator": {"type": "person_name"},
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    client = TestClient(create_app(config_path))
    body = client.get("/api/config").json()
    assert body["valid"] is True

    # What DocumentStep does through changeReferencePdf: swap the PDF and keep
    # the page-type reference map.
    body["reference"]["pdf"] = str(replacement)
    body["reference"]["page"] = 1
    response = client.post("/api/config", json=body)
    assert response.status_code == 200, response.text

    loaded = client.get("/api/config").json()
    assert loaded["valid"] is True, loaded.get("validation_error")
    assert loaded["validation_error"] is None
    assert loaded["reference"]["pdf"] == str(replacement)
    assert loaded["reference"]["pages"] == {"summary": 1, "detail": 2}
    assert loaded["fields"][0]["page_type"] == "summary"


def test_inline_pii_accept_guards_unsaved_config() -> None:
    html = TestClient(create_app(None)).get("/").text
    assert "save or discard config changes before accepting PII" in html
    assert "state.unsaved" in html


def test_inline_annotator_is_pinned_to_the_reference_page() -> None:
    html = TestClient(create_app(None)).get("/").text
    assert "state.reference.page = state.page" not in html
    assert (
        'id="pageinput" type="number" value="1" min="1" disabled'
        in html
    )
    assert "state.page = state.reference.page || 1" in html
