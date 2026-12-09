"""Write stage results and debug artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from formmask_core import Artifact, StageResult


def write_stage_result(result: StageResult, out_dir: Path) -> Artifact:
    """Write a JSON stage report and return it as an artifact."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result.stage}_report.json"
    path.write_text(
        json.dumps(result.to_dict(), indent=2, default=str),
        encoding="utf-8",
    )
    return Artifact(name=path.name, path=path, media_type="application/json")
