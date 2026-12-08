# formmask

Turn a family of identical-layout PDFs (forms, statements, letters) into a **masked synthetic test set** for a vision model: every sensitive value replaced in place with a plausible fake, plus a ground-truth manifest so predictions can be scored.

Local-first, no services, no network at runtime.

## Install

```bash
git clone <repo> ~/git/formmask && cd ~/git/formmask
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python pymupdf numpy opencv-python-headless \
  pillow pyyaml fastapi uvicorn jinja2 reportlab pytest httpx
.venv/bin/python -m pytest -q      # 36 passed
```

## Quickstart

```bash
# 1. a template from one representative document
.venv/bin/python -m formmask init --pdf ~/docs/acct/one.pdf --out ~/docs/acct/acct.yaml

# 2. draw the fields
.venv/bin/python -m formmask serve --config ~/docs/acct/acct.yaml --port 8765
#    ssh -L 8765:localhost:8765 coruscant  ->  http://localhost:8765

# 3. smoke-test one file
.venv/bin/python -m formmask doctor --config ~/docs/acct/acct.yaml --input ~/docs/acct/one.pdf
.venv/bin/python -m formmask run    --config ~/docs/acct/acct.yaml \
  --input ~/docs/acct/one.pdf --out /tmp/smoke --seed 1 --review

# 4. the batch
.venv/bin/python -m formmask run --config ~/docs/acct/acct.yaml \
  --input ~/docs/acct --out ~/docs/acct/masked --seed 7 --review
```

Output: `<name>.masked.pdf` per input, `manifest.jsonl`, `review.html`.

## How it works

1. **Template config** — one YAML names the reference PDF, page, dpi, and each field's box, kind and generator.
2. **Per-page registration** — ORB + `cv2.estimateAffinePartial2D` estimates a 4-DOF similarity (translation, uniform scale, rotation) from the reference page to each target page. Measured on a 150-dpi scan: 0.1 px centre error for shifts up to 80 px, 0.0001 scale error for ±3 %, ≤0.01° angle error.
3. **Deskew** — when the page arrives rotated, the raster is straightened by that angle before any masking, so boxes stay axis-aligned. `deskew: straighten` (default), `rotate-back` (restore the tilt afterwards), or `off`.
4. **Masking, two paths**
   - **text layer**: redact the span with `fill=False`, re-insert at the original baseline with the same size/colour — form rules survive.
   - **scan**: ink-mask inpaint at 300 dpi (rule rows excluded), then draw at the measured baseline.
   - **region** fields (signatures, stamps) additionally paste a generated signature unless the generator is `blank`.
5. **Verification** — the old value is asserted absent from the output text layer, and pixels changed outside the field boxes are counted (`changed_outside_fields`).
6. **Manifest** — one JSONL record per document with boxes in PDF points, old/new values, anchor scores, deskew angle and warnings.

## Config

```yaml
version: 1
name: acct
reference:
  pdf: /path/to/one.pdf
  page: 1
  dpi: 150
defaults:
  search_radius: 60
  min_anchor_score: 0.72
  deskew: straighten        # straighten | rotate-back | off
fields:
  - name: holder_name
    page: 1
    kind: text              # text | blank | region | overlay_image
    box: [218, 186, 420, 204]           # PDF points, top-left origin
    generator: {type: person_name, key: holder}
    verify: true
  - name: signature
    page: 1
    kind: region
    box: [226, 390, 375, 450]
    generator: {type: signature_scribble}
    erase_graphics: bands   # bands | touched | none
  - name: account_number
    page: 1
    kind: text
    anchor: {patch: anchors/acct_label.png, search: [70, 135, 85, 20]}
    box: [222, 139, 294, 153]
    generator: {type: digits, groups: [4, 4, 4], separator: auto}
```

Generators: `person_name`, `first_name`, `last_name`, `email`, `phone`, `digits`, `date`, `address`, `company`, `pick`, `constant`, `blank`, `signature_scribble`. `separator: auto` / `format: auto` copy the punctuation pattern from the original value. Fields sharing a `key` get consistent values within a document.

## CLI

```
formmask init    --pdf SAMPLE.pdf [--page 1] [--dpi 150] --out form.yaml
formmask anchors --config form.yaml
formmask doctor  --config form.yaml --input FILE
formmask run     --config form.yaml --input DIR_OR_GLOB --out OUTDIR \
                 [--seed 1] [--limit N] [--dry-run] [--review]
formmask review  --out OUTDIR
formmask serve   --config form.yaml [--port 8765]
```

## Workbench

`formmask serve` is a single-page local UI (binds 127.0.0.1, no CDN, no build step):

- **Fields** — draw / move / resize boxes on the rendered page, edit name, kind, generator and options, save to YAML (`Ctrl/Cmd+S`).
- **Run** — pick inputs, seed and output dir, watch the batch complete document by document.
- **Review** — full-width table of before/after crops with per-field checkboxes and a reviewed counter.

## Manifest record

```json
{"input":"one.pdf","input_path":"/abs/one.pdf","output":"one.masked.pdf","seed":7,
 "registration":{"inliers":0.96,"scale":0.9998,"angle_deg":-0.01,"method":"similarity"},
 "deskew":[{"page":1,"mode":"straighten","angle_deg":-3.01}],
 "fields":[{"name":"holder_name","kind":"text",
            "box_ref":[218,186,420,204],"box_target":[218.1,186.2,420.0,204.0],
            "old_text":"Kaleb Smith","new_text":"Jordan Alvarez",
            "generator":"person_name","status":"replaced","anchor_score":null}],
 "verify":{"old_removed":true,"changed_outside_fields":0.0},
 "warnings":[]}
```

Boxes are PDF points; for a model working in pixels, `px = pt * dpi / 72`.

Useful queries:

```bash
jq -c 'select(.verify.old_removed == false)' masked/manifest.jsonl
jq -r 'select(.warnings|length>0) | "\(.input): \(.warnings|join("; "))"' masked/manifest.jsonl
jq -r '.fields[] | select(.status|test("raster")) | .name' masked/manifest.jsonl
```

## Tests

```bash
.venv/bin/python -m pytest -q
```

Coverage worth knowing about: text-path round-trip (old value gone, rules intact), scan-path ink masking, registration against a known affine, banded region redaction (signature gone, rule kept), signature replacement, deskew at 3° (straighten / rotate-back / off), the workbench API, and that the served inline JS actually parses (`node --check`).

## Limits

See `NOTES.md`. The ones that matter in practice:

- Registration is a similarity, not a homography — strong keystone/curl shows up as a low inlier ratio and a warning.
- Raster replacement type on *deskewed* scans can come out larger than the original; the straight-page case is guarded by a test.
- No page-type routing: every page in the batch is assumed to be the reference layout.
- Blank fields are not detected as blank; a field with no old value is filled like any other.
