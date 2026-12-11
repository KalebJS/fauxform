"""Pytest fixtures and sample generation."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the fixture generator importable; workspace packages come from `uv sync`.
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from samples.make_samples import main as make_samples_main  # noqa: E402


def _ensure_samples() -> Path:
    samples = ROOT / "samples"
    samples.mkdir(parents=True, exist_ok=True)
    make_samples_main()
    return samples


@pytest.fixture(scope="session")
def samples() -> Path:
    return _ensure_samples()


@pytest.fixture(scope="session")
def text_pdf(samples: Path) -> Path:
    return samples / "form4471c_text.pdf"


@pytest.fixture(scope="session")
def scan_pdf(samples: Path) -> Path:
    return samples / "form4471c_scan.pdf"


@pytest.fixture(scope="session")
def registered_pdf(samples: Path) -> Path:
    return samples / "form4471c_registered.pdf"


@pytest.fixture(scope="session")
def multipage_pdf(samples: Path) -> Path:
    return samples / "multipage_statement.pdf"


@pytest.fixture(scope="session")
def multipage_shifted_pdf(samples: Path) -> Path:
    return samples / "multipage_statement_shifted.pdf"


@pytest.fixture(scope="session")
def w9_pdf(samples: Path) -> Path:
    return samples / "generated" / "w9_filled.pdf"


@pytest.fixture(scope="session")
def w4_pdf(samples: Path) -> Path:
    return samples / "generated" / "w4_filled.pdf"


@pytest.fixture(scope="session")
def i9_pdf(samples: Path) -> Path:
    return samples / "generated" / "i9_filled.pdf"


@pytest.fixture(scope="session")
def w9_scan_pdf(samples: Path) -> Path:
    return samples / "generated" / "w9_scan.pdf"


@pytest.fixture(scope="session")
def notes_base_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_base.pdf"


@pytest.fixture(scope="session")
def notes_long_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_long.pdf"


@pytest.fixture(scope="session")
def notes_headers_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_headers.pdf"


@pytest.fixture(scope="session")
def notes_fallback_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_fallback.pdf"


@pytest.fixture(scope="session")
def notes_typed_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_typed.pdf"


@pytest.fixture(scope="session")
def notes_text_pdf(samples: Path) -> Path:
    return samples / "generated" / "notes_text.pdf"


@pytest.fixture
def tmp_out(tmp_path: Path) -> Path:
    d = tmp_path / "out"
    d.mkdir(parents=True, exist_ok=True)
    return d
