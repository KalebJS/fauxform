"""Run the formmask API with ``python -m formmask_api``."""

from __future__ import annotations

import argparse
import ipaddress
from pathlib import Path

LOOPBACK_HOSTS = {"localhost"}


def _is_loopback(host: str) -> bool:
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    from formmask_api.app import create_app

    parser = argparse.ArgumentParser(
        prog="formmask-api",
        description="Run the local formmask FastAPI workbench.",
    )
    parser.add_argument("--config", help="path to a template YAML")
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="loopback host to bind (default: 127.0.0.1)",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    # The API exposes unauthenticated local-path read/write routes. Binding it
    # to a non-loopback interface would hand those routes to the network.
    if not _is_loopback(args.host):
        parser.error("--host must be a loopback address (127.0.0.1, ::1 or localhost)")

    app = create_app(Path(args.config) if args.config else None)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
