"""Build explicit pipeline contexts from CLI/API inputs."""

from __future__ import annotations

from pathlib import Path

from fauxform_core import PipelineContext, load_config


def build_context(
    *,
    input_path: Path | str,
    out_dir: Path | str,
    config_path: Path | str | None = None,
    seed: int | str = 1,
    page: int | None = None,
    debug_dir: Path | str | None = None,
) -> PipelineContext:
    config = load_config(config_path) if config_path is not None else None
    config_path_obj = Path(config_path) if config_path is not None else None
    return PipelineContext(
        input_path=Path(input_path),
        out_dir=Path(out_dir),
        config=config,
        config_dir=config_path_obj.parent if config_path_obj is not None else None,
        seed=seed,
        debug_dir=Path(debug_dir) if debug_dir is not None else None,
        page=page,
    )
