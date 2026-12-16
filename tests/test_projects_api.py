"""Tests for the UI project-creation endpoint."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
import yaml
from fastapi.testclient import TestClient

from fauxform_api import create_app


def _make_text_pdf(path: Path, pages: int = 1) -> None:
    doc = pymupdf.open()
    for index in range(pages):
        page = doc.new_page(width=612, height=792)
        page.insert_text((200, 200), f"Page {index + 1}", fontsize=12)
    doc.save(str(path))
    doc.close()


def _resolved_reference(raw: dict) -> Path:
    pdf = Path(raw["reference"]["pdf"])
    if not pdf.is_absolute():
        pdf = Path.cwd() / pdf
    return pdf.resolve()


def test_create_project_scaffolds_beside_pdf_and_activates(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    client = TestClient(create_app(None))

    response = client.post("/api/projects", json={"pdf": str(pdf)})

    assert response.status_code == 200, response.text
    payload = response.json()
    target = Path(payload["path"])
    assert target == (tmp_path / "form.yaml").resolve()
    assert target.exists()

    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    assert raw["name"] == "form"
    assert raw["reference"]["pages"] == {"page_1": 1}
    assert "page" not in raw["reference"]
    assert raw["reference"]["dpi"] == 150
    assert raw["fields"] == []
    assert _resolved_reference(raw) == pdf.resolve()

    loaded = client.get("/api/config").json()
    assert loaded["path"] == str(target)
    assert loaded["fields"] == []
    assert loaded["valid"] is True


def test_create_project_honours_name_path_page_and_dpi(tmp_path: Path) -> None:
    pdf = tmp_path / "multipage.pdf"
    _make_text_pdf(pdf, pages=2)
    target = tmp_path / "custom.yaml"
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={
            "pdf": str(pdf),
            "name": "acct",
            "path": str(target),
            "page": 2,
            "dpi": 200,
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["path"] == str(target.resolve())
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert raw["name"] == "acct"
    assert raw["reference"]["pages"] == {"page_1": 2}
    assert raw["reference"]["dpi"] == 200
    assert client.get("/api/config").json()["path"] == str(target.resolve())


def test_create_project_writes_page_types(tmp_path: Path) -> None:
    pdf = tmp_path / "statement.pdf"
    _make_text_pdf(pdf, pages=3)
    target = tmp_path / "statement.yaml"
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={
            "pdf": str(pdf),
            "path": str(target),
            "pages": {"summary": 1, "transactions": 2, "signature": 3},
        },
    )

    assert response.status_code == 200, response.text
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    assert raw["reference"]["pages"] == {
        "summary": 1,
        "transactions": 2,
        "signature": 3,
    }
    assert raw["fields"] == []

    loaded = client.get("/api/config").json()
    assert loaded["version"] == 2
    assert loaded["reference"]["pages"] == {
        "summary": 1,
        "transactions": 2,
        "signature": 3,
    }
    assert loaded["valid"] is True


def test_create_project_trims_page_type_names(tmp_path: Path) -> None:
    pdf = tmp_path / "statement.pdf"
    _make_text_pdf(pdf, pages=2)
    target = tmp_path / "statement.yaml"
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={
            "pdf": str(pdf),
            "path": str(target),
            "pages": {" summary ": 1, " details ": 2},
        },
    )

    assert response.status_code == 200, response.text
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert raw["reference"]["pages"] == {"summary": 1, "details": 2}


@pytest.mark.parametrize(
    ("pages", "message"),
    [
        ({}, "at least one page type"),
        ([("summary", 1)], "must be an object"),
        ({"": 1}, "must not be empty"),
        ({"summary": 0}, "integer >= 1"),
        ({"summary": "x"}, "integer >= 1"),
        ({"summary": 9}, "out of range"),
        ({"summary": 1, " summary ": 2}, "duplicate page type"),
    ],
)
def test_create_project_rejects_bad_page_types(
    tmp_path: Path,
    pages: object,
    message: str,
) -> None:
    pdf = tmp_path / "statement.pdf"
    _make_text_pdf(pdf, pages=2)
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={"pdf": str(pdf), "pages": pages},
    )

    assert response.status_code == 400, response.text
    payload = response.json()
    error = payload.get("detail") or payload.get("error") or ""
    assert message in error


def test_create_project_refuses_existing_without_overwrite(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    target = tmp_path / "form.yaml"
    target.write_text("existing: true\n", encoding="utf-8")
    client = TestClient(create_app(None))

    conflict = client.post("/api/projects", json={"pdf": str(pdf)})

    assert conflict.status_code == 409
    assert conflict.json()["exists"] is True
    assert target.read_text(encoding="utf-8") == "existing: true\n"

    replaced = client.post(
        "/api/projects",
        json={"pdf": str(pdf), "overwrite": True},
    )
    assert replaced.status_code == 200, replaced.text
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    assert raw["fields"] == []


def test_create_project_adds_yaml_suffix(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={"pdf": str(pdf), "path": str(tmp_path / "project")},
    )

    assert response.status_code == 200, response.text
    assert response.json()["path"] == str((tmp_path / "project.yaml").resolve())


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "pdf is required"),
        ({"pdf": "/does/not/exist.pdf"}, "PDF not found"),
        ({"pdf": "{pdf}", "page": 0}, "page must be an integer >= 1"),
        ({"pdf": "{pdf}", "page": 99}, "out of range"),
        ({"pdf": "{pdf}", "dpi": 0}, "dpi must be an integer >= 1"),
        ({"pdf": "{pdf}", "overwrite": "yes"}, "overwrite must be a boolean"),
    ],
)
def test_create_project_rejects_bad_inputs(
    tmp_path: Path,
    payload: dict,
    message: str,
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    body = {
        key: (str(pdf) if value == "{pdf}" else value)
        for key, value in payload.items()
    }
    client = TestClient(create_app(None))

    response = client.post("/api/projects", json=body)

    assert response.status_code == 400, response.text
    payload = response.json()
    error = payload.get("detail") or payload.get("error") or ""
    assert message in error


def test_create_project_rejects_a_directory_target(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_text_pdf(pdf)
    target = tmp_path / "project"
    target.mkdir()
    client = TestClient(create_app(None))

    response = client.post(
        "/api/projects",
        json={"pdf": str(pdf), "path": str(target)},
    )

    assert response.status_code == 400
    assert "directory" in response.json()["error"]


def test_get_config_without_active_project_has_no_invented_raw() -> None:
    client = TestClient(create_app(None))

    body = client.get("/api/config").json()

    assert body == {
        "path": None,
        "valid": True,
        "validation_error": None,
    }
