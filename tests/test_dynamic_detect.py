"""Dynamic ``redact_detected``, detector unions and low-OCR escalation."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import numpy as np
import pymupdf
import pytest
import yaml
from test_multipage import _read_manifest

import formmask_ocr.engine as ocr_engine_module
from formmask_cli import main as cli_main
from formmask_core import PageTransform
from formmask_ocr import OcrPage, OcrWord
from formmask_pipeline.pii import word_boxes

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "notes" / "notes.yaml"


def _has_rapidocr() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def _variant_config(tmp_path: Path, mutate: Callable[[dict], None]) -> Path:
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    mutate(raw)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def _run(
    tmp_path: Path,
    pdf: Path,
    *,
    config: Path = EXAMPLE,
    extra: list[str] | None = None,
) -> tuple[int, dict, Path]:
    out = tmp_path / "out"
    code = cli_main(
        [
            "run",
            "--config",
            str(config),
            "--input",
            str(pdf),
            "--out",
            str(out),
            "--seed",
            "7",
            *(extra or []),
        ]
    )
    return code, _read_manifest(out), out


def _page_rgb(pdf: Path, page_index: int, dpi: int = 72) -> np.ndarray:
    doc = pymupdf.open(str(pdf))
    try:
        pix = doc[page_index].get_pixmap(dpi=dpi)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )[:, :, :3]
    finally:
        doc.close()


def _assert_black(image: np.ndarray, x: int, y: int) -> None:
    assert (image[y, x] < 20).all(), f"pixel ({x}, {y}) is {image[y, x].tolist()}"


def _field(record: dict, name: str) -> dict:
    return next(row for row in record["fields"] if row["name"] == name)


def _runtime_pii(record: dict) -> list[dict]:
    return [row for row in record["fields"] if row["source"] == "runtime_pii"]


def _detect_config(tmp_path: Path, **updates: Any) -> Path:
    def mutate(raw: dict) -> None:
        raw["parse"]["pages"]["notes"].update(
            {"action": "redact_detected", **updates}
        )

    return _variant_config(tmp_path, mutate)


def _fake_engine(
    text: str,
    words: list[tuple[str, list[float]]],
    *,
    confidence: float = 0.98,
) -> Any:
    class FakeEngine:
        name = "rapidocr"

        def extract(self, page, *, image=None, dpi=300):  # noqa: ANN001
            ocr_words = [
                OcrWord(text=word_text, box=list(box), confidence=confidence)
                for word_text, box in words
            ]
            return OcrPage(
                page=page.number + 1,
                width=612.0,
                height=792.0,
                text=text,
                words=ocr_words,
                lines=[],
                engine=self.name,
            )

    return FakeEngine()


def _missing_detector(*_args: Any, **_kwargs: Any) -> Any:
    from formmask_pii import MissingDependency

    raise MissingDependency("presidio is not installed")


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_typed_notes_get_runtime_pii_bars(tmp_path: Path, notes_typed_pdf: Path) -> None:
    config = _detect_config(tmp_path)
    code, record, out = _run(tmp_path, notes_typed_pdf, config=config)

    assert code == 0
    assert record["verify"]["ok"] is True
    assert record["review_required"] is True
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_detected"
    assert parsed["escalated"] is False
    assert parsed["escalation_reason"] is None
    assert parsed["detections"] >= 2
    assert parsed["review_required"] is True

    rows = _runtime_pii(record)
    assert [row["name"] for row in rows] == [
        f"runtime_pii_p3_{index}" for index in range(1, len(rows) + 1)
    ]
    assert {row["pii_type"] for row in rows} >= {"email", "ssn"}
    assert all(row["kind"] == "blank" for row in rows)
    assert all(row["redaction_style"] == "bar" for row in rows)
    assert all(len(row["box_target"]) == 4 for row in rows)
    assert all(len(row["box_ref"]) == 4 for row in rows)

    image = _page_rgb(out / "notes_typed.masked.pdf", 2)
    for row in rows:
        x0, y0, x1, y1 = row["box_target"]
        _assert_black(image, int((x0 + x1) / 2), int((y0 + y1) / 2))

    # Static fields outside the region still mask normally.
    assert _field(record, "notes_date")["status"].startswith("replaced")
    assert _field(record, "notes_signature")["status"].startswith("replaced")

    queue = [
        json.loads(line)
        for line in (out / "pii_queue.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert queue
    assert all(item["auto_masked"] is True for item in queue)
    assert all(item["parse_action"] == "redact_detected" for item in queue)
    assert all(item["page_type"] == "notes" for item in queue)


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_auto_ocr_runs_when_native_text_is_only_outside_the_region(
    tmp_path: Path, notes_typed_pdf: Path
) -> None:
    config = _detect_config(tmp_path, ocr="auto")
    code, record, _out = _run(tmp_path, notes_typed_pdf, config=config)

    assert code == 0
    assert record["status"] == "done"
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_detected"
    assert parsed["escalated"] is False
    assert parsed["escalation_reason"] is None
    assert parsed["detections"] >= 2
    assert {row["pii_type"] for row in _runtime_pii(record)} >= {"email", "ssn"}


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_auto_ocr_keeps_native_text_inside_the_region(
    tmp_path: Path, notes_text_pdf: Path
) -> None:
    config = _detect_config(tmp_path, ocr="auto")
    code, record, _out = _run(tmp_path, notes_text_pdf, config=config)

    assert code == 0
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_detected"
    assert parsed["escalated"] is False
    assert parsed["detections"] >= 1
    assert _runtime_pii(record)


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_handwriting_escalates_to_a_full_bar(
    tmp_path: Path, notes_base_pdf: Path
) -> None:
    config = _detect_config(tmp_path)
    code, record, out = _run(tmp_path, notes_base_pdf, config=config)

    assert code == 0
    assert record["verify"]["ok"] is True
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_all"
    assert parsed["escalated"] is True
    assert parsed["detections"] == 0
    assert parsed["review_required"] is True
    assert "confidence" in parsed["escalation_reason"]
    assert _runtime_pii(record) == []
    bar = _field(record, "notes_redaction_p3")
    assert bar["source"] == "runtime_parse"
    assert bar["redaction_style"] == "bar"
    _assert_black(_page_rgb(out / "notes_base.masked.pdf", 2), 306, 415)
    assert any("on_low_ocr" in warning for warning in record["warnings"])


@pytest.mark.skipif(not _has_rapidocr(), reason="rapidocr is not installed")
def test_stage_mask_runs_detection(
    tmp_path: Path, notes_typed_pdf: Path
) -> None:
    config = _detect_config(tmp_path)
    stage_out = tmp_path / "stage"
    assert (
        cli_main(
            [
                "stage",
                "mask",
                "--config",
                str(config),
                "--input",
                str(notes_typed_pdf),
                "--page",
                "3",
                "--out",
                str(stage_out),
            ]
        )
        == 0
    )

    report = json.loads((stage_out / "mask_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["data"]["parse"]["detections"] >= 2
    assert {
        row["source"] for row in report["data"]["fields"]
    } >= {"runtime_pii"}
    assert report["data"]["pii_candidates"]
    assert all(
        row["auto_masked"] is True for row in report["data"]["pii_candidates"]
    )


def test_missing_rapidocr_escalates_when_allowed(
    tmp_path: Path, notes_base_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing_engine(kind: str, **kwargs):
        raise formmask_ocr.MissingDependency(f"{kind} is not installed")

    import formmask_ocr

    monkeypatch.setattr(ocr_engine_module, "get_engine", missing_engine)
    config = _detect_config(tmp_path, on_low_ocr="redact_all")
    code, record, _out = _run(tmp_path, notes_base_pdf, config=config)

    assert code == 0
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_all"
    assert parsed["escalated"] is True
    assert "rapidocr" in parsed["escalation_reason"]
    assert _field(record, "notes_redaction_p3")["source"] == "runtime_parse"


def test_missing_rapidocr_fails_closed(
    tmp_path: Path, notes_base_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import formmask_ocr

    def missing_engine(kind: str, **kwargs):
        raise formmask_ocr.MissingDependency(f"{kind} is not installed")

    monkeypatch.setattr(ocr_engine_module, "get_engine", missing_engine)
    config = _detect_config(tmp_path, on_low_ocr="fail")
    code, record, _out = _run(tmp_path, notes_base_pdf, config=config)

    assert code != 0
    assert record["status"] == "error"
    assert "rapidocr" in record["error"]


def test_low_ocr_review_keeps_detections_but_flags_the_page(
    tmp_path: Path, notes_text_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = [
        ("Callback", [72.0, 120.0, 130.0, 134.0]),
        ("503-555-0147", [140.0, 120.0, 250.0, 134.0]),
    ]
    fake = _fake_engine("Callback 503-555-0147", words)
    monkeypatch.setattr(ocr_engine_module, "get_engine", lambda *a, **k: fake)
    config = _detect_config(
        tmp_path,
        detectors=["regex"],
        min_ocr_words=99,
        low_ocr_ink_fraction=0.0,
        on_low_ocr="review",
    )
    code, record, _out = _run(tmp_path, notes_text_pdf, config=config)

    assert code == 0
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_detected"
    assert parsed["escalated"] is True
    assert "ink" in parsed["escalation_reason"]
    assert parsed["review_required"] is True
    rows = _runtime_pii(record)
    assert [row["pii_type"] for row in rows] == ["phone"]
    assert not any(
        row["source"] == "runtime_parse" for row in record["fields"]
    )


def test_missing_optional_detector_escalates_to_redact_all(
    tmp_path: Path, notes_text_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = [
        ("Callback", [72.0, 120.0, 130.0, 134.0]),
        ("503-555-0147", [140.0, 120.0, 250.0, 134.0]),
    ]
    fake = _fake_engine("Callback 503-555-0147", words)
    monkeypatch.setattr(ocr_engine_module, "get_engine", lambda *a, **k: fake)
    monkeypatch.setattr("formmask_pii.union.get_detector", _missing_detector)
    config = _detect_config(
        tmp_path,
        detectors=["presidio"],
        on_low_ocr="redact_all",
        min_ocr_words=1,
        low_ocr_ink_fraction=1.0,
    )
    code, record, _out = _run(tmp_path, notes_text_pdf, config=config)

    assert code == 0
    parsed = record["pages"][2]["parse"]
    assert parsed["action"] == "redact_all"
    assert parsed["escalated"] is True
    assert "detector" in parsed["escalation_reason"]
    assert _field(record, "notes_redaction_p3")["source"] == "runtime_parse"


def test_missing_optional_detector_fails_closed(
    tmp_path: Path, notes_text_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = [
        ("Callback", [72.0, 120.0, 130.0, 134.0]),
        ("503-555-0147", [140.0, 120.0, 250.0, 134.0]),
    ]
    fake = _fake_engine("Callback 503-555-0147", words)
    monkeypatch.setattr(ocr_engine_module, "get_engine", lambda *a, **k: fake)
    monkeypatch.setattr("formmask_pii.union.get_detector", _missing_detector)
    config = _detect_config(
        tmp_path,
        detectors=["presidio"],
        on_low_ocr="fail",
        min_ocr_words=1,
        low_ocr_ink_fraction=1.0,
    )
    code, record, _out = _run(tmp_path, notes_text_pdf, config=config)

    assert code != 0
    assert record["status"] == "error"
    assert "detector" in record["error"]


def test_static_field_overlap_drops_the_detection(
    tmp_path: Path, notes_typed_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = [
        ("Callback", [72.0, 120.0, 130.0, 134.0]),
        ("503-555-0147", [140.0, 120.0, 250.0, 134.0]),
        ("SSN", [72.0, 160.0, 100.0, 174.0]),
        ("987-65-4321", [140.0, 160.0, 250.0, 174.0]),
    ]
    fake = _fake_engine(
        "Callback 503-555-0147 SSN 987-65-4321",
        words,
    )
    monkeypatch.setattr(ocr_engine_module, "get_engine", lambda *a, **k: fake)
    config = _detect_config(
        tmp_path,
        detectors=["regex"],
        min_ocr_words=1,
        low_ocr_ink_fraction=1.0,
    )

    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    raw["fields"].append(
        {
            "name": "static_ssn",
            "page_type": "notes",
            "kind": "blank",
            "box": [135, 155, 260, 180],
            "generator": {"type": "blank"},
        }
    )
    config.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    code, record, _out = _run(tmp_path, notes_typed_pdf, config=config)

    assert code == 0
    rows = _runtime_pii(record)
    assert rows
    assert all(row["pii_type"] != "ssn" for row in rows)
    assert "static_ssn" in {row["name"] for row in record["fields"]}


def test_fake_engine_runs_detection_without_rapidocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "notes.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 120), "Callback 503-555-0147", fontsize=12)
        doc.save(str(pdf))
    finally:
        doc.close()

    words = [
        ("Callback", [72.0, 108.0, 130.0, 122.0]),
        ("503-555-0147", [140.0, 108.0, 250.0, 122.0]),
    ]
    fake = _fake_engine("Callback 503-555-0147", words)
    monkeypatch.setattr(ocr_engine_module, "get_engine", lambda *a, **k: fake)

    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "fake-detect",
                "reference": {
                    "pdf": str(pdf),
                    "dpi": 150,
                    "pages": {"notes": 1},
                },
                "recognition": {
                    "ocr": "never",
                    "layout_fallback": False,
                },
                "preprocess": {
                    "auto_rotate": False,
                    "crop": "off",
                    "deskew": "off",
                },
                "parse": {
                    "pages": {
                        "notes": {
                            "mode": "dynamic",
                            "action": "redact_detected",
                            "redaction_style": "bar",
                            "ocr": "always",
                            "ocr_engine": "rapidocr",
                            "detectors": ["regex"],
                            "types": ["phone"],
                            "min_confidence": 0.5,
                            "min_ocr_words": 1,
                            "low_ocr_ink_fraction": 1.0,
                            "on_low_ocr": "redact_all",
                        }
                    }
                },
                "fields": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    code, record, out = _run(tmp_path, pdf, config=config)

    assert code == 0
    rows = _runtime_pii(record)
    assert [row["pii_type"] for row in rows] == ["phone"]
    assert rows[0]["name"] == "runtime_pii_p1_1"
    assert rows[0]["redaction_style"] == "bar"
    assert record["pages"][0]["parse"]["detections"] == 1
    _assert_black(_page_rgb(out / "notes.masked.pdf", 0), 195, 115)


def test_presidio_entity_mapping_covers_redaction_only_types() -> None:
    from formmask_pii import KNOWN_PII_TYPES, generator_for_pii_type
    from formmask_pii.presidio import ENTITY_PII_TYPES

    assert ENTITY_PII_TYPES["LOCATION"] == "location"
    assert ENTITY_PII_TYPES["ORG"] == "org"
    assert ENTITY_PII_TYPES["NRP"] == "nrp"
    assert {"location", "org", "nrp"} <= KNOWN_PII_TYPES
    assert generator_for_pii_type("location") == {"type": "blank"}


def test_word_boxes_filter_low_confidence_words() -> None:
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=612, height=792)
        ocr = OcrPage(
            page=1,
            width=612.0,
            height=792.0,
            text="high low",
            words=[
                OcrWord(text="high", box=[10, 10, 40, 20], confidence=0.9),
                OcrWord(text="low", box=[50, 10, 80, 20], confidence=0.2),
            ],
            engine="rapidocr",
        )
        assert [text for text, _box in word_boxes(page, ocr, min_confidence=0.5)] == [
            "high"
        ]
        native = OcrPage(
            page=1,
            width=612.0,
            height=792.0,
            text="high low",
            words=[
                OcrWord(text="high", box=[10, 10, 40, 20]),
                OcrWord(text="low", box=[50, 10, 80, 20]),
            ],
            engine="native",
        )
        assert [text for text, _box in word_boxes(page, native, min_confidence=0.5)] == [
            "high",
            "low",
        ]
    finally:
        doc.close()


def test_detection_region_falls_back_to_the_whole_page_without_registration(
    tmp_path: Path,
) -> None:
    from formmask_pipeline.dynamic import detection_region
    from formmask_pipeline.prepare import PreparedPage

    prepared = PreparedPage(
        page=1,
        match=SimpleNamespace(page_type="notes"),
        transform=PageTransform(source_width=612, source_height=792),
    )
    policy = SimpleNamespace(page_type="notes", region=[36, 90, 576, 740])
    config = SimpleNamespace()
    region, warnings = detection_region(
        config,
        prepared,
        policy,
        target_page=None,
    )
    assert region == [0.0, 0.0, 612.0, 792.0]
    assert warnings and "whole page" in warnings[0]
