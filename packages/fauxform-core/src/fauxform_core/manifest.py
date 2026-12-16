"""Manifest JSONL reading and writing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_manifest(path: Path, *, missing_ok: bool = False) -> list[dict[str, Any]]:
    """Read and validate manifest JSONL records.

    Every non-blank line must be a JSON object.  Failures raise ``ValueError``
    with the file and line so callers do not have to re-wrap ``JSONDecodeError``.
    """
    if not path.exists():
        if missing_ok:
            return []
        raise ValueError(f"manifest not found: {path}")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"{path}: cannot read manifest: {exc}") from exc
    records: list[dict[str, Any]] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: invalid manifest record: {exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{number}: manifest record must be a JSON object")
        records.append(record)
    return records


def write_manifest(
    records: list[dict[str, Any]],
    out_dir: Path,
    *,
    append: bool = False,
) -> Path:
    """Write manifest records.

    ``append=True`` keeps earlier runs in the same manifest file; the CLI
    keeps the default replace behaviour so a re-run produces a clean manifest.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "manifest.jsonl"
    with open(path, "a" if append else "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, default=_json_default) + "\n")
    return path


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"Cannot serialise {type(obj)}")
