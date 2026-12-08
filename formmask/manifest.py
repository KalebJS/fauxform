"""Manifest JSONL writing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_manifest(records: list[dict[str, Any]], out_dir: Path) -> Path:
    path = out_dir / "manifest.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, default=_json_default) + "\n")
    return path


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"Cannot serialise {type(obj)}")
