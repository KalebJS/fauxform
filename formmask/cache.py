"""Filesystem cache helpers."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any


def cache_dir(config_name: str, root: Path | str | None = None) -> Path:
    """Return the per-config cache directory."""
    if root is None:
        root = Path.home() / ".formmask_cache"
    else:
        root = Path(root)
    return root / config_name


def ensure_cache(config_name: str, root: Path | str | None = None) -> Path:
    d = cache_dir(config_name, root)
    d.mkdir(parents=True, exist_ok=True)
    return d


def file_digest(path: Path | str, algorithm: str = "sha256") -> str:
    h = hashlib.new(algorithm)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()
