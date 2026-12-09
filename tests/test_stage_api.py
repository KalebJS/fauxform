"""Stage registry API and removal of the duplicate pipeline inspector."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from formmask_api import create_app


def _client() -> TestClient:
    return TestClient(create_app(None))


def _config(tmp_path: Path, pdf: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "name": "stage_api",
                "reference": {"pdf": str(pdf), "page": 1, "dpi": 150},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "fields": [
                    {
                        "name": "holder_name",
                        "page": 1,
                        "kind": "text",
                        "box": [222.0, 109.0, 276.0, 123.0],
                        "generator": {"type": "person_name"},
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_stage_list_exposes_registry() -> None:
    body = _client().get("/api/stages").json()
    by_name = {item["name"]: item for item in body}
    assert "mask" in by_name
    assert by_name["pii"]["optional"] is True
    assert by_name["inspect"]["description"]


def test_stage_api_runs_inspect(samples: Path, tmp_path: Path) -> None:
    out = tmp_path / "stages"
    response = _client().post(
        "/api/stage/inspect",
        json={
            "pdf": str(samples / "form4471c.pdf"),
            "out": str(out),
            "debug": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["page_count"] >= 1
    assert body["artifacts"][0]["path"].endswith("inspect_report.json")
    assert (out / "inspect_report.json").exists()


def test_stage_api_resolves_config_reference(samples: Path, tmp_path: Path) -> None:
    config = _config(tmp_path, samples / "form4471c.pdf")
    response = _client().post(
        "/api/stage/preprocess",
        json={"config": str(config), "out": str(tmp_path / "preprocess")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["transform"]["rotation_deg"] == 0


def test_stage_api_rejects_unknown_stage() -> None:
    response = _client().post("/api/stage/nope", json={})
    assert response.status_code == 404
    assert response.json()["ok"] is False


def test_stage_api_requires_a_pdf() -> None:
    response = _client().post("/api/stage/inspect", json={})
    assert response.status_code == 400
    assert "no PDF" in response.json()["error"]


def test_stage_api_rejects_non_integer_page(samples: Path) -> None:
    response = _client().post(
        "/api/stage/inspect",
        json={"pdf": str(samples / "form4471c.pdf"), "page": "first"},
    )
    assert response.status_code == 400
    assert "integer" in response.json()["error"]


def test_pipeline_inspector_is_gone() -> None:
    client = _client()
    assert client.get("/pipeline").status_code == 404
    assert 'href="/pipeline"' not in client.get("/").text
