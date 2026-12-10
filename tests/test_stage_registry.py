"""Scaffold tests for the stage registry, CLI harness and debug reports."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from formmask_cli import main as cli_main
from formmask_pipeline import (
    STAGES,
    DocumentPipeline,
    aggregate_stage_reports,
    build_context,
    describe_stages,
    run_stage,
)


def _config(tmp_path: Path, pdf: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "stage_test",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "preprocess": {"crop": "content"},
                "fields": [
                    {
                        "name": "holder_name",
                        "page_type": "page_1",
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


def test_stage_registry_exposes_the_pipeline(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    debug_dir = tmp_path / "debug"
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "out",
        config_path=config_path,
        page=1,
        debug_dir=debug_dir,
    )

    assert "inspect" in STAGES
    assert "mask" in {item["name"] for item in describe_stages()}

    inspect = run_stage("inspect", context)
    assert inspect.ok
    assert inspect.data["page_count"] >= 1
    assert inspect.artifacts[0].path.exists()

    preprocess = run_stage("preprocess", context)
    assert preprocess.ok
    assert preprocess.data["transform"]["rotation_deg"] == 0
    assert "crop" in preprocess.data and "orientation" in preprocess.data
    assert preprocess.data["crop"]["box"] is not None
    assert preprocess.data["normalized_size"][0] <= preprocess.data["page_size"][0]
    assert preprocess.data["normalized_size"][1] <= preprocess.data["page_size"][1]

    recognize = run_stage("recognize", context)
    assert recognize.ok
    assert recognize.data["page_type"] == "page_1"

    register = run_stage("register", context)
    assert register.ok
    assert register.metrics["inliers"] > 0

    locate = run_stage("locate", context)
    assert locate.ok
    assert locate.metrics["resolved"] == 1

    pii = run_stage("pii", context)
    assert pii.ok
    assert "candidates" in pii.data

    mask = run_stage("mask", context)
    assert mask.ok is True
    assert mask.data["fields"]
    assert mask.artifacts[0].path.exists()

    summary = aggregate_stage_reports(debug_dir.glob("*_report.json"))
    assert {"inspect", "recognize", "register", "locate", "pii", "mask"} <= set(
        summary["stages"]
    )


def test_preprocess_stage_without_config_does_not_crop(
    tmp_path: Path, samples: Path
) -> None:
    context = build_context(
        input_path=samples / "form4471c.pdf",
        out_dir=tmp_path / "out",
        page=1,
    )

    result = run_stage("preprocess", context)

    assert result.ok
    assert result.data["crop"]["box"] is None
    assert result.metrics["crop_box"] is None


def test_stage_page_bounds_are_validated(tmp_path: Path, samples: Path) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)

    for page in (0, -1, 99):
        context = build_context(
            input_path=pdf,
            out_dir=tmp_path / "out",
            config_path=config_path,
            page=page,
        )
        inspect = run_stage("inspect", context)
        assert inspect.ok is False
        assert "out of range" in (inspect.error or "")
        preprocess = run_stage("preprocess", context)
        assert preprocess.ok is False
        assert "out of range" in (preprocess.error or "")
        for stage in ("register", "locate", "pii", "mask"):
            result = run_stage(stage, context)
            assert result.ok is False, stage
            assert "out of range" in (result.error or ""), stage


def test_stage_ocr_honors_the_language_option(
    tmp_path: Path, samples: Path, monkeypatch
) -> None:
    import formmask_pipeline.stages.basic as basic

    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "out",
        config_path=config_path,
        page=1,
    )
    captured: dict = {}
    real_observe = basic.observe_page

    def observe(config, page, page_number, **kwargs):
        captured.update(kwargs)
        return real_observe(config, page, page_number, **kwargs)

    monkeypatch.setattr(basic, "observe_page", observe)

    result = run_stage("ocr", context, language="deu")

    assert result.ok
    assert captured["language"] == "deu"


def test_cli_stage_ocr_passes_language(
    tmp_path: Path, samples: Path, monkeypatch
) -> None:
    import formmask_pipeline.stages.basic as basic

    pdf = samples / "form4471c.pdf"
    config_path = _config(tmp_path, pdf)
    captured: dict = {}
    real_observe = basic.observe_page

    def observe(config, page, page_number, **kwargs):
        captured.update(kwargs)
        return real_observe(config, page, page_number, **kwargs)

    monkeypatch.setattr(basic, "observe_page", observe)

    assert (
        cli_main(
            [
                "stage",
                "ocr",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--page",
                "1",
                "--language",
                "deu",
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 0
    )
    assert captured["language"] == "deu"


def test_stage_ocr_honors_the_language_option_without_a_config(
    tmp_path: Path, samples: Path, monkeypatch
) -> None:
    import formmask_pipeline.stages.basic as basic

    pdf = samples / "form4471c.pdf"
    context = build_context(
        input_path=pdf,
        out_dir=tmp_path / "out",
        page=1,
    )
    captured: dict = {}
    real_extract = basic.extract_text

    def extract(page, **kwargs):
        captured.update(kwargs)
        return real_extract(page, **kwargs)

    monkeypatch.setattr(basic, "extract_text", extract)

    result = run_stage("ocr", context, language="deu")

    assert result.ok
    assert captured["language"] == "deu"


def test_stage_preprocess_uses_reference_dpi(
    tmp_path: Path,
    samples: Path,
    capsys,
) -> None:
    pdf = samples / "form4471c.pdf"
    config_path = tmp_path / "dpi.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "dpi",
                "reference": {"pdf": str(pdf), "dpi": 200, "pages": {"page_1": 1}},
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert (
        cli_main(
            [
                "stage",
                "preprocess",
                "--config",
                str(config_path),
                "--input",
                str(pdf),
                "--out",
                str(tmp_path / "stage"),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["dpi"] == 200


def test_document_pipeline_runs_single_page_config(tmp_path: Path, samples: Path) -> None:
    config_path = _config(tmp_path, samples / "form4471c.pdf")
    context = build_context(
        input_path=samples / "form4471c.pdf",
        out_dir=tmp_path / "out",
        config_path=config_path,
    )
    pipeline = DocumentPipeline(context)

    result = pipeline.run()
    record = result.record
    assert record["manifest_version"] == 2
    assert record["page_count"] == 1
    assert record["pages"][0]["page_type"] == "page_1"
    assert record["fields"][0]["name"] == "holder_name"
    assert record["verify"]["old_removed"] is True


def test_cli_stage_writes_json_and_report(tmp_path: Path, samples: Path, capsys) -> None:
    pdf = samples / "form4471c.pdf"
    out = tmp_path / "cli-stage"

    assert cli_main(["stage", "inspect", "--input", str(pdf), "--out", str(out)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["stage"] == "inspect"
    assert payload["ok"] is True
    assert (out / "inspect_report.json").exists()
