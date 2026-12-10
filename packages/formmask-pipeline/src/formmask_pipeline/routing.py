"""Page-type → reference-page → field routing shared by every entry point."""

from __future__ import annotations

from collections.abc import Mapping

from formmask_core import Config, FieldConfig, PageTemplate
from formmask_core.stages import StageError


def page_templates(config: Config) -> list[PageTemplate]:
    """Return the configured page templates."""
    return list(config.page_templates)


def reference_page_for(config: Config, page_type: str | None) -> int:
    """Return the reference page number for a page type."""
    if page_type is None:
        return config.default_reference_page
    template = config.page_template(page_type)
    if template is None:
        raise StageError(f"unknown page type {page_type!r}")
    return template.reference_page


def reference_page_for_field(config: Config, field: FieldConfig) -> int:
    """Return the reference page a field's box and anchor patch live on."""
    return reference_page_for(config, field.page_type)


def fields_for_target_page(
    config: Config,
    page_number: int,
    page_type: str | None,
) -> list[FieldConfig]:
    """Return fields applicable to one target page.

    Fields route by ``page_type``.  An explicit ``page`` pins a field to that
    target page; otherwise it applies to every page of its type.
    """
    selected: list[FieldConfig] = []
    for field in config.fields:
        if page_type is None or field.page_type != page_type:
            continue
        if field.page_explicit and field.page != page_number:
            continue
        selected.append(field)
    return selected


def fields_for_missing_pages(
    config: Config,
    page_count: int,
) -> list[FieldConfig]:
    """Return pinned fields whose target page does not exist."""
    missing: list[FieldConfig] = []
    for field in config.fields:
        if not field.page_explicit:
            continue
        if field.page < 1 or field.page > page_count:
            missing.append(field)
    return missing


def fields_for_page_type_mismatches(
    config: Config,
    page_count: int,
    recognized_page_types: Mapping[int, str | None],
) -> list[tuple[FieldConfig, str | None]]:
    """Return explicit pins whose target page has another type.

    A pinned field is silently dropped when its page is recognized as a
    different type, or not recognized at all.  Missing pages stay in
    :func:`fields_for_missing_pages` so they keep the ``page-not-present``
    status.
    """
    mismatches: list[tuple[FieldConfig, str | None]] = []
    for field in config.fields:
        if not field.page_explicit:
            continue
        if field.page < 1 or field.page > page_count:
            continue
        actual = recognized_page_types.get(field.page)
        if actual != field.page_type:
            mismatches.append((field, actual))
    return mismatches


def fields_for_absent_page_types(
    config: Config,
    recognized_page_types: Mapping[int, str | None],
) -> list[FieldConfig]:
    """Return unpinned fields whose page type appears nowhere.

    Unpinned fields are intentionally dropped on documents that do not
    contain their page type, but a warning keeps a mistyped ``page_type`` or
    a missing detail page from passing silently.
    """
    present = {
        page_type
        for page_type in recognized_page_types.values()
        if page_type is not None
    }
    return [
        field
        for field in config.fields
        if not field.page_explicit and field.page_type not in present
    ]
