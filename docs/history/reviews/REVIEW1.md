# REVIEW 1 — bugs found by testing against an unseen form

The build passes its own tests, but running it on a *different* form (`tmpcheck/kaleb_acct.yaml`) exposed four defects. Fix all of them, add the regression tests, then prove it.

## 1. A text-layer page must never be rasterized (critical)

`fauxform/masking.py` sets `needs_raster = True` whenever any field is `region`, `overlay_image`, or `blank`, even on a page that has a text layer. Consequence on a real test: the output PDF had **zero characters of text, one full-page image, and zero vector drawings** — the page was flattened, and `text` fields processed via `_mask_text_path` were then discarded when `_replace_page_with_image()` swapped the page out. In the manifest they claimed `status: "replaced"`.

Required behaviour:

- If `page_has_text_layer(page)`, never call `page_to_numpy()` / `_replace_page_with_image()`. All fields on that page are done in PDF space.
- `blank` on a text page: redact the span(s) with `fill=False`.
- `region` on a text page: `add_redact_annot(rect, fill=False)` then `apply_redactions(graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED, images=pymupdf.PDF_REDACT_IMAGE_REMOVE)`. That removes vector strokes and images under the rect without touching anything else. If — and only if — the page background is not plain white (sample the pixels just outside the rect; mean < 250), render **just that rect** at 300 dpi, inpaint it, and `page.insert_image(rect, pixmap=…)` as a small patch. Never the whole page.
- `overlay_image` on a text page: `page.insert_image(rect, filename=…)`.
- The raster path stays for pages without a text layer, and for the fallback when a `text` field's old value cannot be found as a span.
- If a text page does fall back to raster, put `raster_fallback: true` on that field's manifest row and a warning.

## 2. Replacement text is drawn far too large on the raster path

On the scanned input, the three replaced values render visibly bigger than the surrounding text (roughly 1.5×). The font size is evidently derived from the box height. It must be derived from the *existing ink*:

- Render the box at working dpi, take the ink mask (`gray < paper - 45`), measure the glyph bounding-box height in pixels (`h_ink`), ignoring rule rows.
- Helvetica/Arial cap height ≈ 0.72 em, so `font_px ≈ h_ink / 0.72`. Clamp to `[0.6, 1.4] × (box_h_px * 0.62)` to survive a bad measurement.
- Add an optional `font_size_pt` field override in the config for the cases where measurement fails.
- Verify with a test: rendered glyph height of the replacement within ±15 % of the erased glyph height.

## 3. Generated values must keep the field's original format

`4417-2280-9931` became `9142 8704 2135` (spaces) and `1987-04-12` became `05/28/1975`. For a vision-model test set the punctuation pattern is part of what the model is being tested on.

- `digits`: add `separator: auto` (default). When the old text is available, detect the separator (most frequent non-digit character) and the group widths from it; `groups` and `separator` become explicit overrides. New value must match the old string's pattern: `^\d{4}-\d{4}-\d{4}$` stays that shape.
- `date`: add `format: auto` (default). Try a list of formats against the old text (`%Y-%m-%d`, `%m/%d/%Y`, `%d/%m/%Y`, `%m-%d-%Y`, `%B %d, %Y`, `%d %b %Y`, `%Y%m%d`) and reuse whichever matches.
- If the old value is unavailable (scan, `blank`), keep the configured format.

## 4. `anchor_score` is a lie when there is no anchor

Fields with an absolute box report `anchor_score: 1.0`. Emit `null` (and keep the score only for real anchor matches). The review page and manifest must not claim a confidence that was never measured.

## Verification you must run and paste

Use `tmpcheck/kaleb_acct.yaml` (I corrected the signature box; it now covers the signature, not the address row) against both `tmpcheck/form_src.pdf` (text layer) and `tmpcheck/form_scan.pdf` (300 dpi image-only).

For each output, paste:

1. `.venv/bin/python -c "import pymupdf; d=pymupdf.open('OUT'); print(len(d[0].get_text()), len(d[0].get_images()), len(d[0].get_drawings())); print(d[0].get_text())"` — the text PDF must show a non-zero character count with the new values present as text, the scan must show 0.
2. The manifest line, trimmed to `fields[].{name,status,old_text,new_text,anchor_score}`.
3. For the scan output: the measured ink height of each replacement vs the original, in pixels.
4. `pytest -q` summary with the new tests included.

## Rules

- Same repo, same rules as SPEC.md: local commits only, never push, do not touch anything outside `~/git/fauxform`.
- Do not "fix" the tests to match the buggy behaviour; the tests above encode the requirement.
- Commit as `fix:` commits, one per defect, each with its regression test.
