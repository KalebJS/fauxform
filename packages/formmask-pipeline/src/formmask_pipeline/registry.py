"""Stage registry shared by the CLI and the FastAPI backend."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from formmask_core import PipelineContext, StageNotImplemented, StageResult
from formmask_pipeline import stages
from formmask_pipeline.debug import write_stage_result

StageCallable = Callable[..., StageResult]


@dataclass(frozen=True)
class StageSpec:
    name: str
    run: StageCallable
    description: str
    optional: bool = False


STAGES: dict[str, StageSpec] = {
    "inspect": StageSpec("inspect", stages.stage_inspect, "Document metadata and text preview"),
    "preprocess": StageSpec(
        "preprocess", stages.stage_preprocess, "Page orientation/crop/deskew transform"
    ),
    "ocr": StageSpec("ocr", stages.stage_ocr, "Native text extraction (OCR adapter entry point)"),
    "recognize": StageSpec(
        "recognize", stages.stage_recognize, "Assign a page type via rules/sequence"
    ),
    "register": StageSpec(
        "register", stages.stage_register, "Register a target page to its reference page"
    ),
    "locate": StageSpec(
        "locate", stages.stage_locate, "Resolve field boxes through registration/anchors"
    ),
    "pii": StageSpec("pii", stages.stage_pii, "Propose PII candidate fields", optional=True),
    "mask": StageSpec("mask", stages.stage_mask, "Mask one page into a new PDF"),
    "verify": StageSpec("verify", stages.stage_verify, "Verify a run's manifest and output"),
}


def describe_stages() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "optional": spec.optional,
        }
        for spec in STAGES.values()
    ]


def run_stage(name: str, context: PipelineContext, **options: Any) -> StageResult:
    spec = STAGES.get(name)
    if spec is None:
        raise KeyError(f"unknown stage {name!r}; expected one of {sorted(STAGES)}")

    started = time.perf_counter()
    try:
        result = spec.run(context, **options)
    except StageNotImplemented as exc:
        result = StageResult(
            stage=name,
            ok=False,
            error=str(exc),
            warnings=[str(exc)],
        )
    except Exception as exc:  # noqa: BLE001 - stage harness must return a result
        message = f"{type(exc).__name__}: {exc}"
        result = StageResult(
            stage=name,
            ok=False,
            error=message,
            warnings=[message],
        )

    result.elapsed_s = round(time.perf_counter() - started, 4)
    if context.debug_dir is not None:
        result.artifacts.append(write_stage_result(result, context.debug_dir))
    return result
