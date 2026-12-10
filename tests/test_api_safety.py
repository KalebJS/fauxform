"""Regression tests for API state, cancellation and run isolation."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pymupdf
import yaml
from fastapi.testclient import TestClient

from formmask_api import create_app
from formmask_api.__main__ import main as api_main
from formmask_core import load_config
from formmask_pipeline.runner import run_batch


def _make_pdf(path: Path, text: str = "Alice Smith") -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), text, fontsize=12)
    doc.save(str(path))
    doc.close()


def _write_config(tmp_path: Path, pdf: Path, name: str) -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": name,
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "fields": [
                    {
                        "name": f"{name}_field",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [190.0, 185.0, 280.0, 210.0],
                        "generator": {"type": "person_name"},
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    body: dict = {}
    state = "running"
    while state in ("running", "queued") and time.time() < deadline:
        body = client.get(f"/api/run/{job_id}").json()
        state = body["state"]
        time.sleep(0.1)
    return body


def test_cancelled_batch_does_not_start_remaining_documents(tmp_path: Path, samples: Path) -> None:
    config = load_config(samples.parent / "examples" / "form4471c.yaml")
    started: list[tuple[int, Path]] = []
    progress: list[dict] = []

    records = run_batch(
        config,
        config.reference_pdf.parent,
        [tmp_path / "first.pdf", tmp_path / "second.pdf"],
        tmp_path / "out",
        1,
        started=lambda index, path: started.append((index, path)),
        progress=progress.append,
        is_cancelled=lambda: True,
    )

    assert started == []
    assert [record["status"] for record in records] == ["cancelled", "cancelled"]
    assert [item["index"] for item in progress] == [0, 1]
    assert all(item["record"]["status"] == "cancelled" for item in progress)


def test_all_document_errors_mark_the_job_as_error(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "errors")
    out = tmp_path / "out"
    client = TestClient(create_app(config))

    missing = tmp_path / "does-not-exist.pdf"
    response = client.post(
        "/api/run",
        json={"inputs": [str(missing)], "seed": 1, "out": str(out)},
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])

    assert body["state"] == "error"
    assert "all inputs failed" in (body.get("error") or "")


def test_partially_failed_batch_marks_the_job_needs_review(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "needs-review")
    import formmask_api.app as app_module

    def fake_run_batch(config, config_dir, input_paths, out_dir, seed, **kwargs):
        records = []
        for index, input_path in enumerate(input_paths):
            status = "done" if index == 0 else "error"
            record = {
                "manifest_version": 2,
                "input": input_path.name,
                "input_path": str(input_path.resolve()),
                "output": "form.masked.pdf" if status == "done" else "",
                "page_count": 1,
                "pages": [],
                "status": status,
                "fields": [],
                "warnings": [],
                "error": None if status == "done" else "boom",
                "elapsed_s": 0.0,
            }
            records.append(record)
            progress = kwargs.get("progress")
            if progress is not None:
                progress(
                    {"index": index, "total": len(input_paths), "record": record}
                )
        return records

    monkeypatch.setattr(app_module, "run_batch", fake_run_batch)
    client = TestClient(create_app(config))
    response = client.post(
        "/api/run",
        json={"inputs": [str(pdf), str(pdf)], "seed": 1, "out": str(tmp_path / "out")},
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])

    assert body["state"] == "needs-review"
    assert "some inputs failed" in (body.get("error") or "")


def test_run_uses_request_config_and_keeps_run_history(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    active = _write_config(tmp_path, pdf, "active")
    requested = _write_config(tmp_path, pdf, "requested")
    out = tmp_path / "out"

    client = TestClient(create_app(active))
    first = client.post("/api/run", json={"inputs": [str(pdf)], "seed": 1, "out": str(out)})
    assert first.status_code == 200, first.text
    first_body = _wait_for_job(client, first.json()["job_id"])
    assert first_body["state"] == "done", first_body.get("error")

    second = client.post(
        "/api/run",
        json={"config": str(requested), "inputs": [str(pdf)], "seed": 1, "out": str(out)},
    )
    assert second.status_code == 200, second.text
    second_body = _wait_for_job(client, second.json()["job_id"])
    assert second_body["state"] == "done", second_body.get("error")
    assert second_body["config"] == str(requested.resolve())

    # The active config was only used for the run that did not name one, and
    # naming a config in a request must not repoint the server for other tabs.
    assert first_body["config"] == str(active.resolve())
    assert client.get("/api/config").json()["path"] == str(active)

    # Each job gets its own output directory, so masked PDFs and per-run
    # manifests never overwrite an earlier run.
    assert first_body["run_dir"] != second_body["run_dir"]
    for body in (first_body, second_body):
        run_dir = Path(body["run_dir"])
        assert (run_dir / "manifest.jsonl").exists()
        assert (run_dir / "form.masked.pdf").exists()

    history = [
        json.loads(line)
        for line in (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(history) == 2
    assert [record["run_id"] for record in history] == [
        first.json()["job_id"],
        second.json()["job_id"],
    ]
    assert [field["name"] for field in history[1]["fields"]] == ["requested_field"]

    # The requested output path still has a latest-view copy for convenience.
    assert (out / "form.masked.pdf").exists()


def test_blank_output_directory_falls_back_to_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "blank-out")
    client = TestClient(create_app(config))

    response = client.post(
        "/api/run",
        json={"inputs": [str(pdf)], "seed": 1, "out": ""},
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])
    assert body["state"] == "done", body.get("error")
    assert body["out"] == "./out"
    assert (tmp_path / "out" / body["job_id"] / "manifest.jsonl").exists()


def test_run_passes_verification_policy_flags_to_run_batch(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "policy")
    import formmask_api.app as app_module

    captured: dict = {}

    def fake_run_batch(config, config_dir, input_paths, out_dir, seed, **kwargs):
        captured.update(kwargs)
        record = {
            "manifest_version": 2,
            "input": input_paths[0].name,
            "input_path": str(input_paths[0].resolve()),
            "output": "",
            "page_count": 1,
            "pages": [],
            "status": "done",
            "fields": [],
            "warnings": [],
            "elapsed_s": 0.0,
        }
        progress = kwargs.get("progress")
        if progress is not None:
            progress({"index": 0, "total": 1, "record": record})
        return [record]

    monkeypatch.setattr(app_module, "run_batch", fake_run_batch)
    client = TestClient(create_app(config))

    response = client.post(
        "/api/run",
        json={
            "inputs": [str(pdf)],
            "seed": 1,
            "out": str(tmp_path / "out"),
            "allow_unrecognized": True,
            "require_registration": True,
            "require_page_types": True,
        },
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])
    assert body["state"] == "done"
    assert captured["allow_unrecognized"] is True
    assert captured["require_registration"] is True
    assert captured["require_page_types"] is True


def test_run_rejects_non_boolean_policy_flags(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "policy-types")
    client = TestClient(create_app(config))

    response = client.post(
        "/api/run",
        json={
            "inputs": [str(pdf)],
            "seed": 1,
            "out": str(tmp_path / "out"),
            "allow_unrecognized": "yes",
        },
    )

    assert response.status_code == 400, response.text
    assert "must be booleans" in response.json()["error"]


def test_get_config_does_not_activate_malformed_path(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    good = _write_config(tmp_path, pdf, "good")
    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("fields: [", encoding="utf-8")

    client = TestClient(create_app(good))
    response = client.get("/api/config", params={"path": str(malformed)})
    assert response.status_code == 400
    assert client.get("/api/config").json()["path"] == str(good)


def test_cancelled_job_reports_cancelled_documents(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "cancel")
    import formmask_api.app as app_module

    def fake_run_batch(config, config_dir, input_paths, out_dir, seed, **kwargs):
        records = []
        for index, input_path in enumerate(input_paths):
            record = {
                "manifest_version": 2,
                "input": input_path.name,
                "input_path": str(input_path.resolve()),
                "output": "",
                "page_count": 0,
                "pages": [],
                "status": "cancelled",
                "fields": [],
                "warnings": ["cancelled"],
                "elapsed_s": 0.0,
            }
            records.append(record)
            progress = kwargs.get("progress")
            if progress is not None:
                progress(
                    {"index": index, "total": len(input_paths), "record": record}
                )
        return records

    monkeypatch.setattr(app_module, "run_batch", fake_run_batch)
    client = TestClient(create_app(config))
    response = client.post(
        "/api/run",
        json={"inputs": [str(pdf), str(pdf)], "seed": 1, "out": str(tmp_path / "out")},
    )
    assert response.status_code == 200, response.text

    body = _wait_for_job(client, response.json()["job_id"])
    assert body["state"] == "cancelled"
    assert [doc["status"] for doc in body["docs"]] == ["cancelled", "cancelled"]


def test_run_job_keeps_same_named_inputs_distinct(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first_pdf = first_dir / "form.pdf"
    second_pdf = second_dir / "form.pdf"
    _make_pdf(first_pdf, "Alice Smith")
    _make_pdf(second_pdf, "Bob Jones")
    config = _write_config(tmp_path, first_pdf, "duplicate-names")
    out = tmp_path / "out"

    client = TestClient(create_app(config))
    response = client.post(
        "/api/run",
        json={
            "inputs": [str(first_pdf), str(second_pdf)],
            "seed": 1,
            "out": str(out),
        },
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])
    assert body["state"] == "done", body.get("error")

    run_dir = Path(body["run_dir"])
    records = [
        json.loads(line)
        for line in (run_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [Path(record["input_path"]) for record in records] == [
        first_pdf.resolve(),
        second_pdf.resolve(),
    ]
    outputs = [record["output"] for record in records]
    assert len(set(outputs)) == 2
    assert all((run_dir / output).exists() for output in outputs)


def test_a_late_cancel_does_not_rewrite_a_finished_job(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "late-cancel")
    import formmask_api.app as app_module

    def fake_run_batch(config, config_dir, input_paths, out_dir, seed, **kwargs):
        records = []
        for index, input_path in enumerate(input_paths):
            record = {
                "manifest_version": 2,
                "input": input_path.name,
                "input_path": str(input_path.resolve()),
                "output": "",
                "page_count": 0,
                "pages": [],
                "status": "done",
                "fields": [],
                "warnings": [],
                "elapsed_s": 0.0,
            }
            records.append(record)
            progress = kwargs.get("progress")
            if progress is not None:
                progress(
                    {"index": index, "total": len(input_paths), "record": record}
                )
        return records

    monkeypatch.setattr(app_module, "run_batch", fake_run_batch)
    client = TestClient(create_app(config))
    original_write = app_module.write_manifest

    def late_cancel(records, out_dir, *, append=False):
        # Simulate Cancel landing after every record has finished but before
        # the worker assigns the final job state.
        for job in client.app.state.jobs.values():
            job.cancel_event.set()
        return original_write(records, out_dir, append=append)

    monkeypatch.setattr(app_module, "write_manifest", late_cancel)

    response = client.post(
        "/api/run",
        json={"inputs": [str(pdf)], "seed": 1, "out": str(tmp_path / "out")},
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])

    assert body["state"] == "done", body
    assert [doc["status"] for doc in body["docs"]] == ["done"]


def test_run_batch_marks_verification_failures(tmp_path: Path, monkeypatch) -> None:
    import formmask_pipeline.runner as runner_module
    from formmask_pipeline import DocumentResult

    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "verify-failed-record")

    class FakePipeline:
        def __init__(self, context):
            self.context = context

        def run(self):
            return DocumentResult(
                {
                    "manifest_version": 2,
                    "input": pdf.name,
                    "input_path": str(pdf.resolve()),
                    "output": "form.masked.pdf",
                    "page_count": 1,
                    "pages": [],
                    "fields": [],
                    "warnings": [],
                    "verify": {"ok": False, "fields_failed": 1},
                }
            )

    monkeypatch.setattr(runner_module, "DocumentPipeline", FakePipeline)
    records = run_batch(
        config, config.parent, [pdf], tmp_path / "out", 1
    )

    assert records[0]["status"] == "verify-failed"


def test_verify_failed_batch_marks_the_job(
    tmp_path: Path, monkeypatch
) -> None:
    pdf = tmp_path / "form.pdf"
    _make_pdf(pdf)
    config = _write_config(tmp_path, pdf, "verify-failed-job")
    import formmask_api.app as app_module

    def fake_run_batch(config, config_dir, input_paths, out_dir, seed, **kwargs):
        records = []
        for index, input_path in enumerate(input_paths):
            record = {
                "manifest_version": 2,
                "input": input_path.name,
                "input_path": str(input_path.resolve()),
                "output": "",
                "page_count": 0,
                "pages": [],
                "status": "verify-failed",
                "fields": [],
                "warnings": [],
                "verify": {"ok": False, "fields_failed": 1},
                "elapsed_s": 0.0,
            }
            records.append(record)
            progress = kwargs.get("progress")
            if progress is not None:
                progress(
                    {"index": index, "total": len(input_paths), "record": record}
                )
        return records

    monkeypatch.setattr(app_module, "run_batch", fake_run_batch)
    client = TestClient(create_app(config))
    response = client.post(
        "/api/run",
        json={"inputs": [str(pdf)], "seed": 1, "out": str(tmp_path / "out")},
    )
    assert response.status_code == 200, response.text
    body = _wait_for_job(client, response.json()["job_id"])

    assert body["state"] == "verify-failed"
    assert [doc["status"] for doc in body["docs"]] == ["verify-failed"]


def test_pdf_list_can_follow_a_non_active_config(tmp_path: Path) -> None:
    active_dir = tmp_path / "active"
    requested_dir = tmp_path / "requested"
    active_dir.mkdir()
    requested_dir.mkdir()
    active_pdf = active_dir / "active.pdf"
    requested_pdf = requested_dir / "requested.pdf"
    _make_pdf(active_pdf)
    _make_pdf(requested_pdf)
    active = _write_config(active_dir, active_pdf, "active")
    requested = _write_config(requested_dir, requested_pdf, "requested")

    client = TestClient(create_app(active))
    response = client.get("/api/pdfs", params={"config": str(requested)})
    assert response.status_code == 200
    names = {item["name"] for item in response.json()}
    assert "requested.pdf" in names
    assert "active.pdf" not in names


def test_api_host_must_be_loopback() -> None:
    try:
        api_main(["--host", "0.0.0.0"])
    except SystemExit as exc:
        assert exc.code not in (0, None)
    else:  # pragma: no cover - the parser must reject this
        raise AssertionError("non-loopback host was accepted")
