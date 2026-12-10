"""PII workbench routes and acceptance flow."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pymupdf
import yaml
from fastapi.testclient import TestClient

from formmask_api import create_app
from formmask_core import load_config


def _config(tmp_path: Path, pdf: Path) -> Path:
    path = tmp_path / "pii.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "name": "pii_api",
                "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_workbench_exposes_pii_review_controls() -> None:
    html = TestClient(create_app(None)).get("/").text
    for required in (
        'id="tab-pii"',
        'id="piidetector"',
        'id="piiscan"',
        'id="piiqueue"',
        'id="piiloadqueue"',
        'id="piitable"',
        'id="piiaccept"',
    ):
        assert required in html
    assert "/api/pii" in html
    assert "http://" not in html
    assert "https://" not in html


def test_api_pii_scan_and_accept(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    client = TestClient(create_app(config_path))

    response = client.post("/api/pii", json={"pdf": str(pdf), "page": 1})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ok"] is True
    candidates = payload["data"]["candidates"]
    account = next(item for item in candidates if item["pii_type"] == "account")
    assert len(account["box_ref"]) == 4

    response = client.post("/api/pii/accept", json={"candidates": [account]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert [field["name"] for field in body["fields"]] == ["pii_account"]

    loaded = load_config(config_path)
    assert loaded.fields[0].source == "auto_pii"
    assert loaded.fields[0].pii_type == "account"


def test_api_pii_accept_requires_a_config(tmp_path: Path) -> None:
    client = TestClient(create_app(None))
    response = client.post("/api/pii/accept", json={"candidates": []})
    assert response.status_code == 400
    assert response.json()["ok"] is False


def test_api_pii_reports_missing_boxes_instead_of_accepting(
    tmp_path: Path,
    samples: Path,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    client = TestClient(create_app(config_path))

    # A raw candidate without box_ref cannot become a reference-frame field.
    response = client.post(
        "/api/pii/accept",
        json={
            "candidates": [
                {
                    "page": 1,
                    "text": "1234 5678 9012",
                    "pii_type": "account",
                    "confidence": 0.75,
                    "box": [222, 139, 294, 153],
                }
            ]
        },
    )
    assert response.status_code == 400
    assert "reference-page box" in response.json()["error"]


def test_api_reads_the_run_pii_queue(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    rows = [
        {
            "input": "form.pdf",
            "page": 1,
            "text": "alice@example.com",
            "pii_type": "email",
            "confidence": 0.9,
            "box_ref": [10, 20, 30, 40],
        }
    ]
    (out / "pii_queue.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(None))

    response = client.get("/api/pii/queue", params={"out": str(out)})
    assert response.status_code == 200
    assert response.json()[0]["text"] == "alice@example.com"

    empty = client.get("/api/pii/queue", params={"out": str(tmp_path / "none")})
    assert empty.status_code == 200
    assert empty.json() == []


def test_api_pii_queue_falls_back_to_manifest_candidates(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    record = {
        "input": "form.pdf",
        "input_path": str(tmp_path / "form.pdf"),
        "output": "form.masked.pdf",
        "pages": [
            {
                "page": 1,
                "pii_candidates": [
                    {
                        "page": 1,
                        "text": "alice@example.com",
                        "pii_type": "email",
                        "confidence": 0.9,
                        "box_ref": [10, 20, 30, 40],
                    }
                ],
            }
        ],
    }
    (out / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    client = TestClient(create_app(None))
    response = client.get("/api/pii/queue", params={"out": str(out)})
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["text"] == "alice@example.com"
    assert rows[0]["input"] == "form.pdf"


def test_pii_accept_returns_an_absolute_config_path(
    tmp_path: Path, samples: Path, monkeypatch
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    client = TestClient(create_app(config_path))
    monkeypatch.chdir(tmp_path)

    response = client.post(
        "/api/pii/accept",
        json={
            "config": "pii.yaml",
            "candidates": [
                {
                    "page": 1,
                    "text": "1234 5678 9012",
                    "pii_type": "account",
                    "confidence": 0.75,
                    "box_ref": [222, 139, 294, 153],
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["path"] == str(config_path.resolve())
    assert client.get("/api/config").json()["path"] == str(config_path.resolve())


def test_pii_accept_does_not_repoint_the_active_config(
    tmp_path: Path, samples: Path
) -> None:
    pdf = samples / "form4471c.pdf"
    active = _config(tmp_path, pdf)
    other = tmp_path / "other.yaml"
    other.write_text(active.read_text(encoding="utf-8"), encoding="utf-8")
    client = TestClient(create_app(active))

    response = client.post(
        "/api/pii/accept",
        json={
            "config": str(other),
            "candidates": [
                {
                    "page": 1,
                    "text": "1234 5678 9012",
                    "pii_type": "account",
                    "confidence": 0.75,
                    "box_ref": [222, 139, 294, 153],
                }
            ],
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["path"] == str(other.resolve())
    assert load_config(other).fields
    assert load_config(active).fields == []
    assert client.get("/api/config").json()["path"] == str(active.resolve())


def test_api_pii_rejects_out_of_range_pages(
    tmp_path: Path, samples: Path
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    client = TestClient(create_app(config_path))

    for page in (0, -1, 99):
        response = client.post("/api/pii", json={"pdf": str(pdf), "page": page})
        assert response.status_code == 400, (page, response.text)
        assert "out of range" in response.json()["error"], page


def _two_page_pdf(path: Path) -> None:
    doc = pymupdf.open()
    first = doc.new_page(width=612, height=792)
    first.insert_text((135, 95), "ACCOUNT 1234 5678 9012", fontsize=12)
    second = doc.new_page(width=612, height=792)
    second.insert_text((140, 100), "Email: alice@example.com", fontsize=12)
    doc.save(str(path))
    doc.close()


def _scan_config(
    tmp_path: Path,
    pdf: Path,
    *,
    fields: list[dict] | None = None,
) -> Path:
    path = tmp_path / "scan.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "name": "api_scan",
                "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "pii": {"scan_on_run": True, "detector": "regex"},
                "fields": fields
                if fields is not None
                else [
                    {
                        "name": "account",
                        "page": 1,
                        "kind": "text",
                        "box": [130, 75, 320, 105],
                        "generator": {
                            "type": "digits",
                            "groups": [4, 4, 4, 4],
                            "separator": " ",
                        },
                        "verify": True,
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_api_run_scan_on_run_writes_run_queue_and_registers_empty_pages(
    tmp_path: Path,
) -> None:
    pdf = tmp_path / "form.pdf"
    _two_page_pdf(pdf)
    config_path = _scan_config(tmp_path, pdf)
    out = tmp_path / "out"
    client = TestClient(create_app(config_path))

    response = client.post(
        "/api/run",
        json={"config": str(config_path), "inputs": [str(pdf)], "seed": 2, "out": str(out)},
    )
    assert response.status_code == 200, response.text
    job_id = response.json()["job_id"]

    deadline = time.time() + 60
    state = "running"
    while state in ("running", "queued") and time.time() < deadline:
        state = client.get(f"/api/run/{job_id}").json()["state"]
        time.sleep(0.1)
    assert state == "done"

    run_dir = out / job_id
    assert (run_dir / "pii_queue.jsonl").exists()
    run_rows = client.get("/api/pii/queue", params={"out": str(run_dir)}).json()
    assert {row["pii_type"] for row in run_rows} >= {"account", "email"}
    assert {row["config"] for row in run_rows} == {str(config_path.resolve())}
    assert {row["run_id"] for row in run_rows} == {job_id}

    # Pointing at the run root rebuilds the same rows from the manifest.
    root_rows = client.get("/api/pii/queue", params={"out": str(out)}).json()
    assert {row["input"] for row in root_rows} == {"form.pdf"}
    assert {row["pii_type"] for row in root_rows} >= {"account", "email"}
    assert {row["config"] for row in root_rows} == {str(config_path.resolve())}
    assert {row["run_id"] for row in root_rows} == {job_id}

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    pages = {page["page"]: page for page in record["pages"]}
    assert pages[1]["fields"] and pages[1]["registration"] is not None
    # Page 2 has no configured fields, but recognition still registered it.
    assert pages[2]["fields"] == []
    assert pages[2]["registration"] is not None
    assert pages[2]["status"] == "no-fields"
    assert pages[2]["pii_candidates"]


def test_api_run_allows_empty_fields_for_pii_discovery(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _two_page_pdf(pdf)
    config_path = _scan_config(tmp_path, pdf, fields=[])
    out = tmp_path / "out"
    client = TestClient(create_app(config_path))

    response = client.post(
        "/api/run",
        json={
            "config": str(config_path),
            "inputs": [str(pdf)],
            "seed": 2,
            "out": str(out),
        },
    )
    assert response.status_code == 200, response.text
    job_id = response.json()["job_id"]

    deadline = time.time() + 60
    state = "running"
    while state in ("running", "queued") and time.time() < deadline:
        state = client.get(f"/api/run/{job_id}").json()["state"]
        time.sleep(0.1)
    assert state == "done"

    rows = client.get(
        "/api/pii/queue", params={"out": str(out / job_id)}
    ).json()
    assert {row["pii_type"] for row in rows} >= {"account", "email"}

