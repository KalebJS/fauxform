"""Batch runner shared by CLI and workbench server."""

from __future__ import annotations

import glob as stdlib_glob
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import pymupdf

from fauxform_core.config import Config
from fauxform_core.stages import PipelineContext
from fauxform_pipeline.document import DocumentPipeline


def resolve_inputs(pattern: str) -> list[Path]:
    """Resolve a directory or glob to a sorted list of input PDF paths.

    Prior masked outputs are skipped, so pointing ``--input`` at a run's
    output directory does not produce ``*.masked.masked.pdf``. Paths are
    deduplicated after resolution.
    """
    p = Path(pattern)
    if p.is_dir():
        candidates = [path for path in p.iterdir() if path.is_file()]
    else:
        candidates = [Path(x) for x in stdlib_glob.glob(pattern)]

    seen: set[Path] = set()
    inputs: list[Path] = []
    for candidate in sorted(candidates):
        name = candidate.name.lower()
        if not name.endswith(".pdf") or name.endswith(".masked.pdf"):
            continue
        try:
            key = candidate.resolve()
        except OSError:
            key = candidate.absolute()
        if key in seen:
            continue
        seen.add(key)
        inputs.append(candidate)
    return inputs


def open_reference(config: Config) -> tuple[pymupdf.Document, int]:
    """Open the reference PDF and return (doc, page_index)."""
    doc = pymupdf.open(str(config.reference_pdf.resolve()))
    page_index = config.default_reference_page - 1
    return doc, page_index


def _write_pii_queue(records: list[dict[str, Any]], out_dir: Path) -> None:
    """Write the batch's PII candidates as a review queue.

    Candidates are advisory on static pages: the runner never adds fields to
    the config or masks them.  On dynamic parse pages the policy applies the
    candidate during masking, and the row carries ``auto_masked`` and
    ``parse_action`` so review can tell applied spans from advisory ones.
    """
    rows: list[dict[str, Any]] = []
    for record in records:
        for candidate in record.get("pii_candidates") or []:
            rows.append(
                {
                    "input": record.get("input"),
                    "input_path": record.get("input_path"),
                    "output": record.get("output"),
                    "config": record.get("config"),
                    "run_id": record.get("run_id"),
                    **candidate,
                }
            )
    path = out_dir / "pii_queue.jsonl"
    if not rows:
        path.unlink(missing_ok=True)
        return
    path.write_text(
        "".join(json.dumps(row, default=str) + "\n" for row in rows),
        encoding="utf-8",
    )


def run_batch(
    config: Config,
    config_dir: Path,
    inputs: list[Path],
    out_dir: Path,
    seed: int | str,
    progress: Callable[[dict[str, Any]], None] | None = None,
    started: Callable[[int, Path], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    config_path: Path | None = None,
    run_id: str | None = None,
    allow_unrecognized: bool = False,
    require_registration: bool = False,
    require_page_types: bool = False,
) -> list[dict[str, Any]]:
    """Process a list of PDFs and return one manifest record per input.

    ``config_path`` and ``run_id`` are written to every record so PII queue
    rows retain the config that produced them and can be accepted into the
    right YAML even when several runs share an output root.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    stem_counts = Counter(input_path.stem.casefold() for input_path in inputs)
    stem_used: Counter[str] = Counter()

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
            stem = input_path.stem
            if stem_counts[stem.casefold()] > 1:
                stem_used[stem.casefold()] += 1
                stem = f"{stem}-{stem_used[stem.casefold()]}"
            context = PipelineContext(
                input_path=input_path,
                out_dir=out_dir,
                config=config,
                config_dir=config_dir,
                seed=seed,
                output_stem=stem,
                allow_unrecognized=allow_unrecognized,
                require_registration=require_registration,
                require_page_types=require_page_types,
            )
            result = DocumentPipeline(context).run()
            record = result.record
            if config_path is not None:
                record["config"] = str(config_path.resolve())
            if run_id is not None:
                record["run_id"] = run_id
            verify = record.get("verify")
            record["status"] = (
                "verify-failed"
                if isinstance(verify, dict) and verify.get("ok") is False
                else "done"
            )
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

    _write_pii_queue(records, out_dir)
    return records
