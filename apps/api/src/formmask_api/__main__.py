"""Run the formmask API with ``python -m formmask_api``."""

from __future__ import annotations

import argparse
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    from formmask_api.app import create_app

    parser = argparse.ArgumentParser(
        prog="formmask-api",
        description="Run the local formmask FastAPI workbench.",
    )
    parser.add_argument("--config", help="path to a template YAML")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    app = create_app(Path(args.config) if args.config else None)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
