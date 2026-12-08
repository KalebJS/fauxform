"""Batch runner shared by CLI and workbench server."""

from __future__ import annotations

import glob as stdlib_glob
import time
from pathlib import Path
from typing import Any, Callable

import pymupdf

from formmask.config import Config
from formmask.masking import process_document
from formmask.registration import register_reference_to_target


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

    doc, page_index = open_reference(config)
    ref_page = doc[page_index]
    try:
        for i, input_path in enumerate(inputs):
            if started is not None:
                started(i, input_path)
            if is_cancelled is not None and is_cancelled():
                for remaining in inputs[i:]:
                    records.append(
                        {
                            "input": remaining.name,
                            "output": "",
                            "status": "cancelled",
                            "fields": [],
                            "warnings": ["cancelled"],
                            "elapsed_s": 0.0,
                        }
                    )
                break

            start = time.time()
            try:
                tgt_doc = pymupdf.open(str(input_path))
                tgt_page = tgt_doc[0]
                registration = register_reference_to_target(
                    ref_page, tgt_page, config.reference_dpi, config.name
                )
                tgt_doc.close()

                output_path = out_dir / f"{input_path.stem}.masked.pdf"
                record = process_document(
                    input_path,
                    output_path,
                    config,
                    registration,
                    config_dir,
                    seed,
                )
                record["status"] = "done"
                record["input_path"] = str(input_path.resolve())
                record["elapsed_s"] = round(time.time() - start, 2)
            except Exception as exc:
                record = {
                    "input": input_path.name,
                    "input_path": str(input_path.resolve()),
                    "output": "",
                    "status": "error",
                    "fields": [],
                    "warnings": [],
                    "error": f"{type(exc).__name__}: {exc}",
                    "elapsed_s": round(time.time() - start, 2),
                }
            records.append(record)
            if progress is not None:
                progress({"index": i, "total": len(inputs), "record": record})
    finally:
        doc.close()

    return records
