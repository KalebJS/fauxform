# fauxform — concept build spec

Read this file top to bottom, then build it. Do not ask questions; make reasonable choices and note them in README.md.

## What this is

A local-first tool for turning a *family* of identical-layout document PDFs (forms, statements, letters) into a **masked synthetic test set for a vision model**, by:

1. defining field regions **once** on a reference page,
2. batch-processing many PDFs from the same family,
3. replacing each field's content **in place** with a plausible generated value,
4. emitting a **ground-truth manifest** (page, box, old value, new value, confidence) and a **review page**.

It is not a document management system and has no cloud component. Python only.

## Non-negotiable product rules

- **Never leave recoverable text behind.** After processing, the original value must not be extractable from the output PDF's text layer. Verify this in code, not just in tests.
- **Erase the ink, not the box.** On raster/scanned pages, a rectangular white fill destroys form rules and leaves an obvious patch. Use the ink-mask + inpaint recipe below.
- **Preserve page geometry.** Never warp the whole output page. Registration is used only to *locate*; all drawing happens in the target page's own coordinate space.
- **Everything reproducible.** Same seed + config + input ⇒ byte-identical manifest values (PDF bytes may differ).
- **Config is the product.** No hidden state; a YAML file plus a reference page fully describes a template.

## Runtime

- Python 3.12 via `uv` (already installed at /opt/homebrew/bin/uv). The venv is at `.venv` and already has: pymupdf numpy opencv-python-headless pillow pyyaml fastapi uvicorn jinja2 reportlab pytest.
- Run things as `.venv/bin/python -m fauxform ...` and `.venv/bin/python -m pytest -q`.
- No network access at runtime. No downloading fonts, no CDN assets in the web UI.
- CLI framework: argparse (stdlib). No typer/click.

## Coordinate conventions (get this right first)

- All config coordinates are **PDF points, top-left origin, y down**, on the **reference page** (PyMuPDF convention).
- Field boxes in config are `[x0, y0, x1, y1]` on that reference page, in points.
- A reference page is rendered at `dpi` (default 150) for image work. Conversions: `px = pt * dpi / 72`.
- Registration estimates a **partial affine / similarity** (4 DOF: tx, ty, uniform scale, rotation) mapping reference pixels → target pixels, via `cv2.estimateAffinePartial2D` on ORB matches with RANSAC. Expose `apply(pt_ref) -> (x, y)`, `scale`, `angle_deg`, and `inlier_ratio`.

## Config schema (YAML)

```yaml
version: 1
name: form4471c
reference:
  pdf: samples/form4471c.pdf
  page: 1          # 1-based
  dpi: 150
defaults:
  search_radius: 60      # px, anchor search window padding
  min_anchor_score: 0.72
  font_family: auto      # auto = match the erased span's font/size
fields:
  - name: holder_name
    page: 1
    kind: text                      # text | blank | region | overlay_image
    anchor:                         # optional; omit to use absolute box
      patch: anchors/holder_label.png   # cropped from reference at same dpi
      search: [40, 40, 260, 24]         # optional search window in ref points
    box: [222, 189, 340, 205]       # ref points; x0,y0,x1,y1
    generator:
      type: person_name
      key: holder                   # values with the same key are consistent
    verify: true                    # assert old value gone
  - name: account_number
    page: 1
    kind: text
    anchor: {patch: anchors/acct_label.png}
    box: [222, 219, 360, 235]
    generator: {type: digits, groups: [4, 4, 4]}
  - name: signature
    page: 1
    kind: region
    box: [218, 405, 400, 450]
    generator: {type: signature_scribble}
```

`kind` semantics:
- `text` — erase the box contents, draw the generated string at the original baseline, matching original font size (text-layer path) or measured cap height (raster path).
- `blank` — erase only.
- `region` — erase a region of non-text content (signature, photo, stamp) using the raster inpaint path even on a text PDF (render that page region to an image, erase, paste back).
- `overlay_image` — paste `generator.image` (PNG path) into the box, scaled to fit, preserving aspect.

Generator types (implement all, deterministic, no `faker` dependency):
`person_name`, `first_name`, `last_name`, `email`, `phone`, `digits` (with `groups`), `date` (with `format`, `min_age`/`max_age`), `address`, `company`, `pick` (with `choices`), `constant` (with `value`), `blank`, `signature_scribble` (procedurally drawn PNG in memory).

Value consistency: resolve values through a cache keyed by `(doc_seed, key or (type, field_name))`. The same `key` always yields the same value within a document; a different document seed yields different values. Seed = `sha256(config.name + input file name + run seed)`.

## CLI

```
fauxform init  --pdf SAMPLE.pdf --page 1 --out form.yaml [--dpi 150]
fauxform anchors --config form.yaml [--auto]     # crop anchor patches named in config from the reference
fauxform run   --config form.yaml --input DIR_OR_GLOB --out OUTDIR [--seed 1] [--limit N] [--dry-run]
fauxform review --out OUTDIR                      # writes OUTDIR/review.html
fauxform serve  --config form.yaml [--port 8765]  # annotator web UI
fauxform doctor --config form.yaml --input FILE   # print registration + per-field anchor scores, no writing
```

`run` writes, per input: `OUTDIR/<stem>.masked.pdf`, plus `OUTDIR/manifest.jsonl` (one line per doc, schema below), plus the review page on `--review` or via `fauxform review`.

Manifest record:

```json
{"input":"a.pdf","output":"a.masked.pdf","seed":1,"pages":1,
 "sha256_in":"…","sha256_out":"…",
 "registration":{"inliers":0.91,"scale":1.001,"angle_deg":0.14,"method":"similarity"},
 "fields":[{"name":"holder_name","page":1,"kind":"text",
            "box_ref":[222,189,340,205],"box_target":[222.1,189.4,340.0,204.9],
            "anchor_score":0.97,"old_text":"Kaleb Smith","new_text":"Jordan Alvarez",
            "generator":"person_name","status":"replaced"}],
 "verify":{"old_removed":true,"changed_outside_fields":0.0002},
 "warnings":[]}
```

## The two masking paths (measured ground truth — do not "improve" these)

Both were verified on this machine; the numbers below are real.

### Path A — page has a text layer

Do **not** pass `text=` to `add_redact_annot`: it auto-shrinks the string to fit the rect, and `fill=(1,1,1)` paints over form rules so every underline under the field breaks. Correct recipe:

```python
span = find_span(page, old_text)                     # from page.get_text("dict")
page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
page.apply_redactions()
page.insert_text(span["origin"], new_text,
                 fontname=map_font(span["font"]), fontsize=span["size"],
                 color=rgb_from_int(span["color"]))
```

Measured: new span origin and size match the original exactly (0.00 pt), old string absent from `get_text()`, neighbouring text and rules untouched.

If `old_text` cannot be found (value unknown), fall back to the anchor/box location and use the raster path for that field.

### Path B — page is a scan (no text layer)

`page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)` genuinely patches pixels (verified: crop std 72.3 → 4.2, dark-ink fraction 0.125 → 0.0) but the `fill=(1,1,1)` rectangle leaves a clean patch and severs any rule crossing it. So:

1. Render the page at 300 dpi (`page.get_pixmap(dpi=300)`).
2. For the field box (+4 px pad): `paper = median(gray)`, `ink = (paper - gray) > 45`.
3. Drop rows whose ink coverage across the box exceeds 55 % — those are rules, not glyphs. Dilate the remaining mask by 3×3.
4. `cv2.inpaint(roi, mask, 3, cv2.INPAINT_TELEA)`.
5. Draw the replacement with PIL at the original baseline using `draw.text((x, y), text, font=..., anchor="ls")`, font size `pt * dpi / 72`, colour sampled from the darkest 5 % of the original glyph pixels.
6. Rebuild the page image into the PDF at the same page size (points), no warping.

Rectangle-erase with an eyeballed baseline leaves a strike-through, a leading stub and a lighter patch; ink-mask inpaint is indistinguishable at 200 dpi.

## Registration + anchor search

- Render reference page at config dpi → `ref.png` (cache under `.fauxform_cache/<config-name>/`).
- Target: render page at same dpi. ORB (nfeatures=4000) + BFMatcher(NORM_HAMMING) + ratio test 0.75 → `estimateAffinePartial2D(..., RANSAC, 3.0)`. Reject if inliers < 12 or inlier ratio < 0.25; then record a warning and fall back to identity (still process, mark `registration.method = "identity-fallback"`).
- Anchor search: take the anchor patch, map its nominal position into target space, crop a search window of `search_radius` px around it, `cv2.matchTemplate(window, patch, cv2.TM_CCOEFF_NORMED)`, take peak. Record score. If score < `min_anchor_score`, emit a warning and use the nominal box.
- Never score an anchor on a flat background (degenerate NCC); skip patches with std < 4.

## Annotator (`fauxform serve`)

Small FastAPI app, no build step, no CDN:

- `GET /` → page with a document picker (PDFs in the config's reference dir + any `*.pdf` under `samples/`), page number box, and an `<img>` of the rendered page (`GET /api/page?pdf=…&page=1&dpi=150`).
- Drag to draw rectangles over the image; each becomes a field row in a side panel: name, kind, generator type, key.
- "Export YAML" → `POST /api/config` writes the YAML next to the reference (or downloads it).
- Keep it under ~300 lines of HTML+JS. Vanilla JS, canvas overlay on the image, CSS `touch-action: none`.

## Review page

`fauxform review --out OUTDIR` writes a static `review.html`: per document, per field, a side-by-side crop (before / after) rendered from the PDFs at 200 dpi, plus the manifest row as a table, plus a checkbox column (`data-field="…"`) so a human can tick through them. Embed crops as base64 PNG so the file is portable.

## Tests (must all pass)

`tests/` with pytest, using `samples/make_samples.py` to generate fixtures with reportlab (not committed binaries):

1. `test_text_path_roundtrip` — text-layer form: old value gone from output text, new value present, a neighbouring field unchanged, the rule under the field still drawn (compare rule-row ink fraction ≥ 0.95 of original).
2. `test_scan_path` — 300 dpi image-only PDF: no text layer; ink fraction inside the field drops below 2 % of original; rule row continuity ≥ 0.9; no pixel changes outside field boxes (≤ 0.1 % of page pixels).
3. `test_registration` — scan with known affine (rotate 1.5°, scale 0.99, shift 20 px): estimated angle within 0.5°, scale within 0.01, anchor score > 0.8.
4. `test_manifest` — one record per input, required keys present, `verify.old_removed` true.
5. `test_generators_deterministic` — same seed+key ⇒ same value; different seed ⇒ different value; `digits` respects group widths; `date` respects format.
6. `test_review_page` — `review.html` exists, contains one `<img` per field, and the expected field names.
7. `test_cli_dry_run` — `--dry-run` writes no PDFs but prints a plan.

## Deliverables

- Working package, CLI, tests, `samples/make_samples.py`, `examples/form4471c.yaml`, README with quickstart and a "how it works" section, and `NOTES.md` listing every judgement call.
- `git init` + conventional commits (one per coherent unit: scaffold, config+render, registration+anchors, masking paths, generators, manifest+verify, review, annotator, docs/tests). Commit locally only — **never push anywhere**.
- Finish by running `.venv/bin/python -m pytest -q` and `.venv/bin/python -m fauxform run --config examples/form4471c.yaml --input samples --out /tmp/fm_out --seed 7 --review` and pasting the real output.

## Rules for you, the agent

- Do not modify anything outside `~/git/fauxform`.
- Do not install system packages or use sudo.
- Do not add network calls, telemetry, or non-stdlib services.
- If a requirement is ambiguous, pick the simplest thing that satisfies the tests, and record the choice in NOTES.md.
- When done, print: the pytest summary line, the `ls` of outputs, the first manifest line, and the path to `review.html`.
