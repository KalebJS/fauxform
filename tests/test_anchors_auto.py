"""Regression: ``formmask anchors --auto`` adds anchors without rewriting fields."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import yaml

from formmask_cli import main as cli_main
from formmask_core import load_config


def test_anchors_auto_assigns_patches_and_preserves_optional_keys(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), "Alice Smith", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    cfg_path = tmp_path / "form.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "anchors_auto",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "fields": [
                    {
                        "name": "name_field",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [190.0, 185.0, 300.0, 215.0],
                        "generator": {"type": "person_name"},
                        "verify": False,
                        "font_size_pt": 12,
                        "erase_graphics": "none",
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert cli_main(["anchors", "--config", str(cfg_path), "--auto"]) == 0

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    field = raw["fields"][0]
    assert field["anchor"] == {"patch": "anchors/name_field_label.png"}
    # Optional keys must survive the --auto rewrite.
    assert field["font_size_pt"] == 12
    assert field["erase_graphics"] == "none"

    patch = tmp_path / "anchors" / "name_field_label.png"
    assert patch.exists() and patch.stat().st_size > 0

    # The config still parses and the assigned anchor is usable.
    parsed = load_config(cfg_path)
    assert parsed.fields[0].anchor is not None
    assert parsed.fields[0].anchor.patch == "anchors/name_field_label.png"


def test_anchors_auto_keeps_generated_patches_relative_for_absolute_existing_paths(
    tmp_path: Path,
) -> None:
    pdf = tmp_path / "form.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), "Alice Smith", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    cfg_path = tmp_path / "form.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "anchors_absolute",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "fields": [
                    {
                        "name": "existing",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [190.0, 185.0, 300.0, 215.0],
                        "anchor": {
                            "patch": str((tmp_path / "patches" / "existing.png").resolve()),
                            "search": [185, 180, 120, 40],
                        },
                        "generator": {"type": "person_name"},
                    },
                    {
                        "name": "new_field",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [190.0, 230.0, 300.0, 260.0],
                        "generator": {"type": "person_name"},
                    },
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert cli_main(["anchors", "--config", str(cfg_path), "--auto"]) == 0

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    generated = next(field for field in raw["fields"] if field["name"] == "new_field")
    assert generated["anchor"]["patch"] == "patches/new_field_label.png"
    assert (tmp_path / "patches" / "new_field_label.png").exists()


def test_anchors_writes_to_the_configured_patch_directory(tmp_path: Path) -> None:
    pdf = tmp_path / "form.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((200, 200), "Alice Smith", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    cfg_path = tmp_path / "form.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "name": "anchors_dir",
                "reference": {"pdf": str(pdf), "dpi": 150, "pages": {"page_1": 1}},
                "defaults": {"search_radius": 60, "min_anchor_score": 0.72},
                "fields": [
                    {
                        "name": "name_field",
                        "page_type": "page_1",
                        "page": 1,
                        "kind": "text",
                        "box": [190.0, 185.0, 300.0, 215.0],
                        "anchor": {
                            "patch": "patches/name_field.png",
                            "search": [185, 180, 120, 40],
                        },
                        "generator": {"type": "person_name"},
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert cli_main(["anchors", "--config", str(cfg_path)]) == 0

    assert (tmp_path / "patches" / "name_field.png").exists()
    assert not (tmp_path / "anchors" / "name_field.png").exists()
