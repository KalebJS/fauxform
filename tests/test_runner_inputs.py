"""CLI/API input discovery skips masked outputs and duplicate paths."""

from __future__ import annotations

from pathlib import Path

from formmask_pipeline.runner import resolve_inputs


def test_resolve_inputs_skips_masked_outputs_case_insensitively(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "b.PDF").write_bytes(b"%PDF-1.4")
    (tmp_path / "a.masked.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "b.MASKED.PDF").write_bytes(b"%PDF-1.4")
    (tmp_path / "page.page2.masked.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "notes.txt").write_text("not a pdf", encoding="utf-8")

    assert [path.name for path in resolve_inputs(str(tmp_path))] == [
        "a.pdf",
        "b.PDF",
    ]


def test_resolve_inputs_dedupes_resolved_paths(tmp_path: Path) -> None:
    source = tmp_path / "a.pdf"
    source.write_bytes(b"%PDF-1.4")
    (tmp_path / "z-link.pdf").symlink_to(source)

    resolved = resolve_inputs(str(tmp_path / "*.pdf"))

    assert [path.name for path in resolved] == ["a.pdf"]


def test_resolve_inputs_glob_skips_masked_outputs_and_sorts(tmp_path: Path) -> None:
    for name in ("b.pdf", "a.pdf", "c.masked.pdf", "d.MASKED.PDF"):
        (tmp_path / name).write_bytes(b"%PDF-1.4")

    assert [path.name for path in resolve_inputs(str(tmp_path / "*.pdf"))] == [
        "a.pdf",
        "b.pdf",
    ]
