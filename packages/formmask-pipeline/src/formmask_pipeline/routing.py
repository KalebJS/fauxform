"""Page-type → reference-page → field routing shared by every entry point."""

from __future__ import annotations

from collections.abc import Mapping

from formmask_core import Config, FieldConfig, PageTemplate
from formmask_core.stages import StageError


def page_templates(config: Config) -> list[PageTemplate]:
    """Return the configured templates, synthesizing the v1 page_1 template."""
    if config.page_templates:
        return list(config.page_templates)
    return [PageTemplate("page_1", config.reference_page)]


def reference_page_for(config: Config, page_type: str | None) -> int:
    """Return the reference page number for a recognized page type."""
    if page_type is None:
        return config.reference_page
    template = config.page_template(page_type)
    if template is None:
        raise StageError(f"unknown page type {page_type!r}")
    return template.reference_page


def reference_page_for_field(config: Config, field: FieldConfig) -> int:
    """Return the reference page a field's box and anchor patch live on."""
    if field.page_type is not None:
        return reference_page_for(config, field.page_type)
    return config.reference_page


def fields_for_target_page(
    config: Config,
    page_number: int,
    page_type: str | None,
) -> list[FieldConfig]:
    """Return fields applicable to one target page.

    v2 fields route by ``page_type``; an explicit ``page`` on such a field pins
    it to that target page.  Fields without a ``page_type`` keep the v1
    page-number routing.
    """
    selected: list[FieldConfig] = []
    for field in config.fields:
        if field.page_type is not None:
            if page_type is None or field.page_type != page_type:
                continue
            if field.page_explicit and field.page != page_number:
                continue
            selected.append(field)
        elif field.page == page_number:
            selected.append(field)
    return selected


def fields_for_missing_pages(
    config: Config,
    page_count: int,
) -> list[FieldConfig]:
    """Return fields pinned to a target page that does not exist.

    v1 fields always pin a page number.  v2 fields pin one only when ``page``
    is explicit; otherwise they fan out to every page of their page type and
    are not affected by the document page count.
    """
    missing: list[FieldConfig] = []
    for field in config.fields:
        if field.page_type is not None and not field.page_explicit:
            continue
        if field.page < 1 or field.page > page_count:
            missing.append(field)
    return missing


def fields_for_page_type_mismatches(
    config: Config,
    page_count: int,
    recognized_page_types: Mapping[int, str | None],
) -> list[tuple[FieldConfig, str | None]]:
    """Return explicit v2 pins whose target page has another type.

    A pinned field is silently dropped when its page is recognized as a
    different type, or not recognized at all.  Missing pages stay in
    :func:`fields_for_missing_pages` so they keep the ``page-not-present``
    status.
    """
    mismatches: list[tuple[FieldConfig, str | None]] = []
    for field in config.fields:
        if field.page_type is None or not field.page_explicit:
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
    """Return unpinned v2 fields whose page type appears nowhere.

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
        if field.page_type is not None
        and not field.page_explicit
        and field.page_type not in present
    ]
