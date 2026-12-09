"""PII workbench routes and acceptance flow."""

from __future__ import annotations

from pathlib import Path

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
