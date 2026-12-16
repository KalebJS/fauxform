"""Guard the canonical example config against silent UI/artifact rewrites."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from fauxform_cli import main as cli_main
from fauxform_core import load_config

ROOT = Path(__file__).parent.parent
CONFIG = ROOT / "examples" / "form4471c.yaml"


def test_canonical_example_fields_and_anchors() -> None:
    config = load_config(CONFIG)
    assert config.name == "form4471c"
    assert [field.name for field in config.fields] == [
        "holder_name",
        "account_number",
        "date_of_birth",
        "signature",
    ]

    anchored = {field.name: field for field in config.fields if field.anchor is not None}
    assert set(anchored) == {"holder_name", "account_number", "date_of_birth"}
    for name, field in anchored.items():
        anchor = field.anchor
        assert anchor is not None
        assert anchor.search is not None and len(anchor.search) == 4, name
        assert (CONFIG.parent / anchor.patch).exists(), f"missing anchor patch for {name}"
        # Canonical boxes stay in whole reference points, not browser-rounded
        # floats or page-local preview coordinates.
        assert all(float(value).is_integer() for value in field.box), name

    signature = next(field for field in config.fields if field.name == "signature")
    assert signature.anchor is None
    assert signature.kind == "region"
    assert signature.generator.get("type") == "signature_scribble"

    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    assert raw["reference"] == {
        "pdf": "samples/form4471c.pdf",
        "dpi": 150,
        "pages": {"page_1": 1},
    }
    assert raw["preprocess"] == {"crop": "off"}
    assert raw["defaults"] == {
        "search_radius": 60,
        "min_anchor_score": 0.72,
    }
    # Keep the canonical file in the unified shape: no recognition block, every
    # field typed with page_1, and explicit target-page pins.
    assert "page_templates" not in raw
    assert "recognition" not in raw
    assert all(field["page_type"] == "page_1" for field in raw["fields"])
    assert all(field["page"] == 1 for field in raw["fields"])
    assert not any(field.get("source") == "auto_pii" for field in raw["fields"])


def test_canonical_example_smoke_run(tmp_path: Path, samples: Path) -> None:
    out = tmp_path / "out"
    assert (
        cli_main(
            [
                "run",
                "--config",
                str(CONFIG),
                "--input",
                str(samples / "form4471c.pdf"),
                "--out",
                str(out),
                "--seed",
                "7",
            ]
        )
        == 0
    )

    record = json.loads(
        (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["verify"]["ok"] is True
    by_name = {row["name"]: row for row in record["fields"]}
    assert set(by_name) == {
        "holder_name",
        "account_number",
        "date_of_birth",
        "signature",
    }
    assert all(row["status"].startswith(("replaced", "erased")) for row in by_name.values())
    # Anchored fields were located through their patches, not just absolute boxes.
    for name in ("holder_name", "account_number", "date_of_birth"):
        assert by_name[name]["anchor_score"] is not None, name
    assert by_name["signature"]["anchor_score"] is None
