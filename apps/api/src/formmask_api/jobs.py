"""Background batch job state for the workbench API."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    id: str
    state: str
    out: str
    started: float
    docs: list[dict[str, Any]]
    config: str | None = None
    run_dir: str | None = None
    error: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


JOBS: dict[str, Job] = {}
