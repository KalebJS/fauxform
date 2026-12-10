"""Fetch the pinned public-domain form templates used by realistic fixtures.

The repository vendors these PDFs so tests never touch the network.  Run this
script only when refreshing a template or recovering a deleted copy::

    python samples/fetch_templates.py
    python samples/fetch_templates.py --force

Every download is checked against the pinned SHA-256 before it replaces the
local file.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"

# name -> (url, sha256)
TEMPLATE_SOURCES = {
    "irs_fw9.pdf": (
        "https://www.irs.gov/pub/irs-pdf/fw9.pdf",
        "2d420cbb4123dcf1fb82595b2359cfbb5d81f00b9df9d359fcc7af361d093f53",
    ),
    "irs_fw4.pdf": (
        "https://www.irs.gov/pub/irs-pdf/fw4.pdf",
        "92444d8856ce55d9e25dca8b6d1420634fc68b11e1ab1f760916ea29ddd312b2",
    ),
    "uscis_i9.pdf": (
        "https://www.uscis.gov/sites/default/files/document/forms/i-9.pdf",
        "780f348c34df694bb0b4dbbfaf9f22b99b9757b80d16a37ba89aadf069597281",
    ),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "formmask-template-fetcher/1.0"},
    )
    temporary = destination.with_suffix(destination.suffix + ".part")
    with urllib.request.urlopen(request, timeout=60) as response:
        temporary.write_bytes(response.read())
    temporary.replace(destination)


def fetch(force: bool = False) -> int:
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in TEMPLATE_SOURCES.items():
        destination = TEMPLATES / name
        if destination.exists() and not force:
            actual = _sha256(destination)
            if actual == expected:
                print(f"{name}: present ({actual[:12]}...)")
                continue
            print(f"{name}: hash mismatch, re-downloading", file=sys.stderr)
        print(f"{name}: downloading {url}")
        _download(url, destination)
        actual = _sha256(destination)
        if actual != expected:
            destination.unlink(missing_ok=True)
            raise SystemExit(
                f"{name}: downloaded hash {actual} does not match pinned {expected}"
            )
        print(f"{name}: ok ({actual[:12]}...)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-download even when the local file already matches",
    )
    args = parser.parse_args(argv)
    return fetch(force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())
