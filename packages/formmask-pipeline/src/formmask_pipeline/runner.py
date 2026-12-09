"""Batch runner shared by CLI and workbench server."""

from __future__ import annotations

import glob as stdlib_glob
import time
from pathlib import Path
from typing import Any, Callable

import pymupdf

from formmask_core.config import Config
from formmask_core.stages import PipelineContext
from formmask_pipeline.document import DocumentPipeline


def resolve_inputs(pattern: str) -> list[Path]:
    """Resolve a directory or glob to a sorted list of PDF paths."""
    p = Path(pattern)
    if p.is_dir():
        return sorted(p.glob("*.pdf"))
    return sorted(Path(x) for x in stdlib_glob.glob(pattern) if x.lower().endswith(".pdf"))


def open_reference(config: Config) -> tuple[pymupdf.Document, int]:
    """Open the reference PDF and return (doc, page_index)."""
    doc = pymupdf.open(str(config.reference_pdf.resolve()))
    page_index = config.reference_page - 1
    return doc, page_index


def run_batch(
    config: Config,
    config_dir: Path,
    inputs: list[Path],
    out_dir: Path,
    seed: int | str,
    progress: Callable[[dict[str, Any]], None] | None = None,
    started: Callable[[int, Path], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """Process a list of PDFs and return one manifest record per input."""
    out_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []

    for i, input_path in enumerate(inputs):
        if is_cancelled is not None and is_cancelled():
            for offset, remaining in enumerate(inputs[i:]):
                record = {
                    "manifest_version": 2,
                    "input": remaining.name,
                    "input_path": str(remaining.resolve()),
                    "output": "",
                    "page_count": 0,
                    "pages": [],
                    "status": "cancelled",
                    "fields": [],
                    "warnings": ["cancelled"],
                    "elapsed_s": 0.0,
                }
                records.append(record)
                if progress is not None:
                    progress(
                        {"index": i + offset, "total": len(inputs), "record": record}
                    )
            break

        if started is not None:
            started(i, input_path)

        start = time.time()
        try:
            context = PipelineContext(
                input_path=input_path,
                out_dir=out_dir,
                config=config,
                config_dir=config_dir,
                seed=seed,
            )
            result = DocumentPipeline(context).run()
            record = result.record
            record["status"] = "done"
            record["input_path"] = str(input_path.resolve())
            record["elapsed_s"] = round(time.time() - start, 2)
        except Exception as exc:
            record = {
                "manifest_version": 2,
                "input": input_path.name,
                "input_path": str(input_path.resolve()),
                "output": "",
                "page_count": 0,
                "pages": [],
                "status": "error",
                "fields": [],
                "warnings": [],
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.time() - start, 2),
            }
        records.append(record)
        if progress is not None:
            progress({"index": i, "total": len(inputs), "record": record})

    return records
