"""API routes turn bad client input into 400s, not 500s."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from formmask_api import create_app


def _make_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=400)
    page.insert_text((40, 60), "Alice Smith", fontsize=12)
    doc.save(str(path))
    doc.close()


def test_pii_rejects_a_non_integer_page(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    client = TestClient(create_app(None))

    response = client.post("/api/pii", json={"pdf": str(pdf), "page": "not-a-page"})

    assert response.status_code == 400, response.text
    assert "page must be an integer" in response.json()["error"]


def test_crop_rejects_a_malformed_box(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    client = TestClient(create_app(None))

    for box in ("1,2,3", "a,b,c,d", "1,2,3,nan"):
        response = client.get(
            "/api/crop",
            params={"pdf": str(pdf), "page": 1, "box": box},
        )
        assert response.status_code == 400, (box, response.text)
        assert "box" in response.json()["detail"]


def test_pii_rejects_a_missing_or_malformed_config(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    client = TestClient(create_app(None))

    missing = tmp_path / "missing.yaml"
    response = client.post(
        "/api/pii",
        json={"pdf": str(pdf), "page": 1, "config": str(missing)},
    )
    assert response.status_code == 400, response.text
    assert "config not found" in response.json()["error"]

    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("fields: [", encoding="utf-8")
    response = client.post(
        "/api/pii",
        json={"pdf": str(pdf), "page": 1, "config": str(malformed)},
    )
    assert response.status_code == 400, response.text
    assert "could not load config" in response.json()["error"]


def test_manifest_rejects_a_malformed_line(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.jsonl").write_text('{"input": "a.pdf"}\n{not json}\n', encoding="utf-8")
    client = TestClient(create_app(None))

    response = client.get("/api/manifest", params={"out": str(out)})

    assert response.status_code == 400, response.text
    assert "invalid manifest" in response.json()["error"]


def test_page_and_crop_reject_a_missing_pdf(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"
    client = TestClient(create_app(None))

    page = client.get("/api/page", params={"pdf": str(missing), "page": 1})
    assert page.status_code == 400, page.text
    assert "PDF not found" in page.json()["detail"]

    crop = client.get(
        "/api/crop",
        params={"pdf": str(missing), "page": 1, "box": "1,1,20,20"},
    )
    assert crop.status_code == 400, crop.text
    assert "PDF not found" in crop.json()["detail"]
