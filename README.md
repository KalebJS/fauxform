<p align="center">
  <img src="docs/assets/banner.png?v=2" alt="fauxform — deterministic PDF masking for synthetic test sets" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-60a5fa?style=flat-square" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-f59e0b?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/local--first-no%20network%20runtime-22c55e?style=flat-square" alt="Local-first, no network at runtime">
  <img src="https://img.shields.io/badge/UI-React%20%2B%20Vite-61afef?style=flat-square" alt="React + Vite UI">
  <img src="https://img.shields.io/badge/API-FastAPI-a78bfa?style=flat-square" alt="FastAPI API">
</p>

# fauxform

Turn a family of identical-layout PDFs (forms, statements, letters) into a
**masked synthetic test set** for a vision model: every sensitive value replaced
in place with a plausible fake, plus a ground-truth manifest so predictions can
be scored.

Local-first, deterministic, no services, no network at runtime.

<p align="center">
  <img src="docs/screenshots/fields.png?v=2" alt="fauxform Fields step showing an I-9 reference page with field boxes overlaid and the selected field's editor open" width="100%">
</p>

<p align="center"><em>Fields: draw and configure boxes in reference-page PDF points on a real I-9, with page types, generators and entity keys edited beside the page.</em></p>

## What it does

- **One template per layout family** — a version 2 YAML maps page types to
  reference pages and each field to PDF-point boxes, a kind and a deterministic
  value generator.
- **Finds the right page** — recognition walks page-map overrides, text rules,
  bookmarks/page labels, visible headings, whole-document sequence alignment and
  an ORB layout fallback; OCR is opt-in and local.
- **Masks in place without flattening** — text-layer redaction, hybrid local
  patches, 300-dpi raster inpainting and region signatures; form rules and link
  annotations survive, while metadata, widgets and non-link annotations are
  removed.
- **Dynamic pages** — per-page-type `parse` policies draw a full-region bar or
  detect/redact spans with OCR and low-confidence fallback; `parse.fallback`
  handles pages recognition cannot match, with explicit `review_required` records.
- **PII review is advisory** — `forms`/`regex`/optional Presidio detection queues
  candidates and grouped entities during runs; nothing is accepted or written to
  YAML until you explicitly accept it.
- **Verified output and manifest v2** — every page is checked for removed old
  values, unchanged outside-field pixels, surviving widgets and metadata; the
  manifest records reference/target/source boxes, anchors and warnings, and
  `fauxform eval` aggregates reports for CI.
- **Local API + React SPA** — a loopback-only FastAPI backend and Vite app cover
  the full Document → Template → Fields → Run → Review workflow, with before/after
  crops and page inspection.

For the complete user journey — create a template, draw fields, smoke-test,
run a batch and review the output with either the SPA or the CLI — see
[`docs/usage.md`](docs/usage.md).

## Screenshots

### Project and template

The SPA starts from an existing config or scaffolds one beside a reference PDF.
Page types map each distinct layout to its reference page, and dynamic parse
policies can be edited per page type.

<p align="center">
  <img src="docs/screenshots/document.png?v=2" alt="fauxform Document step showing a loaded I-9 config, reference PDF details and four page thumbnails with page-type labels" width="100%">
</p>

<p align="center"><em>Document: open a config, inspect the reference PDF and its page labels, then jump to page types or fields.</em></p>

<p align="center">
  <img src="docs/screenshots/template.png?v=2" alt="fauxform Template step for the notes packet showing page-type cards, reference page numbers, field counts and a dynamic redact_all badge" width="100%">
</p>

<p align="center"><em>Template: five page types for the notes packet with field counts, reference pages and the dynamic parse badge on the notes page.</em></p>

### Batch runs

Test a single reference PDF or run a directory batch; progress and warnings are
reported per document.

<p align="center">
  <img src="docs/screenshots/run.png?v=2" alt="fauxform Run step showing the I-9 reference selected, run settings, a completed job with 1 of 1 done and a progress table" width="100%">
</p>

<p align="center"><em>Run: test the reference PDF with a seed and output directory, then watch per-document status, warnings and output location.</em></p>

### Review and verification

Review summarizes verification health and field statuses, shows before/after
crops for every field, inspects full pages with overlays and exposes the PII
review queue with suggested entities.

<p align="center">
  <img src="docs/screenshots/review-fields.png?v=2" alt="fauxform Review Field crops tab with verification summary, field status badges and before/after crops of I-9 fields with old to new values" width="100%">
</p>

<p align="center"><em>Field crops: verification summary, field statuses and before/after crops with old → new values from the I-9 batch.</em></p>

<p align="center">
  <img src="docs/screenshots/review-pages.png?v=2" alt="fauxform Review Page inspector showing the notes packet page 3 before and after with the dynamic parse redaction bar and verification metrics" width="100%">
</p>

<p align="center"><em>Page inspector: the notes page before and after its dynamic parse bar, with recognition, registration, parse and verification metrics.</em></p>

<p align="center">
  <img src="docs/screenshots/review-pii.png?v=2" alt="fauxform Review PII queue showing pending candidates and suggested entity cards with member crops and Accept entity buttons" width="100%">
</p>

<p align="center"><em>PII queue: advisory candidates grouped into suggested entities (Date, Employee, …) with crops and explicit Accept entity actions.</em></p>

## Repository layout

This is a `uv` workspace. Each pipeline stage is an independently installable
package under `packages/`; deployable apps live under `apps/`.

```
apps/
  api/                      fauxform-api     FastAPI backend (API-only; UI is apps/web)
  web/                      fauxform-web     alpha React/Vite SPA
packages/
  fauxform-core/            config, PDF rendering, geometry, manifest, stage contracts
  fauxform-entities/        advisory PII entity grouping for review
  fauxform-generators/      deterministic fake values and signatures
  fauxform-registration/    ORB registration + anchor search
  fauxform-preprocess/      orientation, content crop, deskew, PageTransform
  fauxform-ocr/             native text + Tesseract/RapidOCR adapters
  fauxform-pages/           page templates, rules, sequence alignment, layout fallback
  fauxform-pii/             PII candidates, box mapping and field acceptance
  fauxform-masking/         text-layer and raster masking engine
  fauxform-pipeline/        batch runner, stage registry, review, evaluation
  fauxform-cli/             the `fauxform` command
  fauxform/                 umbrella package (keeps `python -m fauxform`)
tests/                      integration suite
examples/                   canonical template + multi-page examples
samples/                    generated fixture PDFs
scripts/                    reproducible README screenshot capture
docs/                       architecture, design notes, assets and screenshots
  assets/                   logo, banner and README branding
  screenshots/              captured SPA screenshots
```

Dependencies point in one direction:

```
fauxform-core         (leaf)
fauxform-generators   (leaf)

fauxform-registration → core
fauxform-preprocess   → core
fauxform-ocr          → core
fauxform-entities     → core
fauxform-pii          → core
fauxform-pages        → core + registration
fauxform-masking      → core + generators + registration
fauxform-pipeline     → core + entities + masking + preprocess + ocr + pages + pii
fauxform-api          → core + pipeline
fauxform-cli          → core + registration + pipeline + api
```

`docs/architecture.md` describes the multi-page pipeline, stage table and the
remaining work.

## Install

```bash
git clone <repo> fauxform && cd fauxform
uv sync                    # creates .venv and installs the workspace + dev tools
```

`uv sync` installs every workspace package in editable mode, plus `pytest`,
`httpx`, `reportlab`, `pytesseract` and `ruff`. Image-only orientation also
needs the `tesseract` binary on `PATH`; without it those pages keep their
original orientation. Recognition OCR is opt-in:

```bash
uv pip install -e 'packages/fauxform-ocr[tesseract]'   # + local tesseract binary
uv pip install -e 'packages/fauxform-ocr[rapidocr]'
uv pip install -e 'packages/fauxform-pii[presidio]'    # + local spaCy model
```

## Quickstart

```bash
# 1. a template from one representative document
uv run fauxform init --pdf ~/docs/acct/one.pdf --out ~/docs/acct/acct.yaml

# 2. draw the fields in the alpha SPA (terminal 1: API, terminal 2: Vite)
uv run fauxform serve --config ~/docs/acct/acct.yaml --port 8765
pnpm --dir apps/web install
pnpm --dir apps/web run dev        # http://127.0.0.1:5173
#    ssh -L 5173:localhost:5173 -L 8765:localhost:8765 coruscant

# 3. smoke-test one file
uv run fauxform doctor --config ~/docs/acct/acct.yaml --input ~/docs/acct/one.pdf
uv run fauxform run    --config ~/docs/acct/acct.yaml \
  --input ~/docs/acct/one.pdf --out /tmp/smoke --seed 1 --review

# 4. the batch
uv run fauxform run --config ~/docs/acct/acct.yaml \
  --input ~/docs/acct --out ~/docs/acct/masked --seed 7 --review
```

`fauxform init` is optional for the UI. Start `uv run fauxform serve` without
`--config` and click **New project** in the SPA to create the YAML beside a
chosen PDF. The end-to-end walkthrough is in [`docs/usage.md`](docs/usage.md).

Output: `<name>.masked.pdf` per input, `manifest.jsonl`, `review.html`.
Configs normalize pages by default (orientation, optional perspective correction,
content crop, raster deskew). Set `preprocess.crop: off` when the original page
geometry must be preserved; orientation and raster deskew still apply.

## How it works

1. **Template config** — one YAML names the reference PDF, dpi, page types
   and each field's box, kind and generator (`fauxform-core`). Every config
   declares `reference.pages` and every field has a `page_type`; a single-page
   form is one `page_1` type.
2. **Page recognition** — a whole-document cascade:
   `recognition.page_map` overrides → text rules → PDF bookmark/page label →
   visible heading → sequence alignment (repeats anywhere, optional entries) →
   single-template fallback → ORB layout fallback. Bookmark titles match page
   types case- and punctuation-insensitively (`Summary - account` → `summary`);
   page labels require an exact match for short page types and allow a
   `continued` prefix for names of four or more characters. `recognition.labels`
   maps a page type to printed top-band headings (`Notes`,
   `Additional information`); `Notes (continued)` and `cont.` match `Notes`.
   Body text is never scanned for headings. OCR runs when the native text layer
   is missing/short (`recognition.ocr: auto`), always, or never. Pages that
   cannot be matched are recorded in the manifest and still normalized like
   every other page, but no fields are masked on them. When the config defines
   fields, an unmatched page fails verification; pass `--allow-unrecognized` to
   accept it. Identity-registration fallbacks fail under
   `--require-registration`, and absent configured page types fail under
   `--require-page-types`.
3. **Preprocessing** — each page gets a `PageTransform`:
   clockwise quarter-turn orientation (native text direction, or optional
   Tesseract OSD for image-only pages), opt-in perspective correction
   (auto-detected page quad for camera/photo scans, or explicit
   `perspective_quad` corners), content
   crop with `margin_pt`, and raster deskew. Reference pages stay raw; field
   boxes and anchor patches are still authored in reference-page points. Text
   pages are never rasterized: orientation and crop are applied with PDF
   `/Rotate` and `/CropBox`, and perspective/deskew are skipped
   (`fauxform-preprocess`).
4. **Per-page registration** — each target page, rendered in its normalized
   frame, is registered against the reference page for its recognized page
   type. ORB + `cv2.estimateAffinePartial2D` estimates a 4-DOF similarity
   (translation, uniform scale, rotation). The matrix maps reference pixels to
   normalized target pixels. Measured on a 150-dpi scan: 0.1 px centre error for
   shifts up to 80 px, 0.0001 scale error for ±3 %, ≤0.01° angle error
   (`fauxform-registration`).
5. **Masking, two paths** (`fauxform-masking`)
   - **text layer**: redact the span with `fill=False`, re-insert at the original
     baseline with the same size/colour — form rules survive.
   - **image-backed text pages**: after redacting the OCR text, a local inpainted
     patch removes the visible scan ink inside each field box. The page stays a
     text page; only local patches are added.
   - **scan**: ink-mask inpaint at 300 dpi (rule rows excluded), then draw at the
     measured baseline.
   - **region** fields (signatures, stamps) additionally paste a generated
     signature unless the generator is `blank`. Redaction uses pixel-level image
     blanking, never whole-image removal.
   - **AcroForm widgets** intersecting a field box are deleted and their old
     values recorded in the manifest; widgets elsewhere are removed when the
     output is sanitized.
6. **Verification** — every page is checked: old values are asserted absent from
   the output text layer, widget values are gone, and image-backed/raster field
   boxes must show a visible ink change. Pixels changed outside field boxes are
   counted (`changed_outside_fields`), normalizing the input through its
   `PageTransform` before the pixel diff. Missing pages, page-count drift,
   out-of-range requested pages, leftover metadata/attachments/annotations and
   surviving widgets fail verification.
7. **Manifest v2** — one JSONL record per document with a `pages` array,
   per-page preprocess/recognition/registration/verification, flattened fields
   for review compatibility, boxes in PDF points, old/new values,
   anchor scores, deskew angle and warnings (`fauxform-pipeline`). Field rows
   carry `box_ref` (reference), `box_target` (normalized output) and
   `box_source` (raw input page) so previews can crop both PDFs correctly.
8. **Output hygiene** — the masked PDF clears document metadata/XMP and
   embedded files, removes every widget and non-link annotation, and nulls
   `/AcroForm`. Link annotations survive (re-mapped through the page transform
   when a raster page is replaced), and page labels are preserved. The
   `sanitize` manifest block records what was removed.

## Config

```yaml
version: 2
name: acct
reference:
  pdf: /path/to/one.pdf
  dpi: 150
  pages: {page_1: 1}          # one page type per distinct layout
defaults:
  search_radius: 60
  min_anchor_score: 0.72
preprocess:
  auto_rotate: true         # native text direction + optional Tesseract OSD
  crop: content             # content | off
  deskew: straighten        # straighten | rotate-back | off
  perspective: false        # opt-in auto-detect for camera/photo scans
  # perspective_quad: [x0, y0, x1, y1, x2, y2, x3, y3]  # manual override
  margin_pt: 6
fields:
  - name: holder_name
    page_type: page_1
    page: 1                 # optional target-page pin
    kind: text              # text | blank | region | overlay_image
    box: [218, 186, 420, 204]           # PDF points, top-left origin
    generator: {type: person_name, key: holder}
    verify: true
  - name: signature
    page_type: page_1
    page: 1
    kind: region
    box: [226, 390, 375, 450]
    generator: {type: signature_scribble}
    erase_graphics: bands   # bands | touched | none
  - name: account_number
    page_type: page_1
    page: 1
    kind: text
    anchor: {patch: anchors/acct_label.png, search: [70, 135, 85, 20]}
    box: [222, 139, 294, 153]
    generator: {type: digits, groups: [4, 4, 4], separator: auto}
```

`preprocess.crop` and `preprocess.deskew` accept booleans (`false` disables,
`true` selects the default behaviour), `auto`, and case-insensitive names such
as `Straighten` or `OFF`. `defaults.crop` / `defaults.deskew` act as config-wide
fallbacks when the `preprocess` keys are absent or null; the `preprocess` block
wins. `preprocess.crop` defaults to `content`; set it to `off` to preserve the
original page geometry.

`erase_graphics: none` keeps drawing objects in the PDF content stream while
the local patch still masks the field visually. It preserves PDF structure, not
visible graphics, and is not a way to remove vector data; use `bands` or
`touched` when the old art must be deleted.

### Freeform notes page

A page type can opt into runtime parsing with a `parse` block:

```yaml
reference:
  pages: {summary: 1, notes: 2}
parse:
  pages:
    notes:
      mode: dynamic
      action: redact_all          # redact_all | redact_detected
      redaction_style: bar        # bar | erase
      region: [36, 90, 576, 740]  # reference-page points
  fallback:
    mode: off                     # off | dynamic
    action: redact_all
    redaction_style: bar
```

`redact_all` adds one ephemeral region field per policy page and erases the
region before drawing a black bar. Configure `region` outside any static
fields; the run fails closed if a static field intersects it on the reference
page or after registration. Omit `region` only when the page type has no
static fields; that redacts the whole normalized page. Runtime fields are not
written to YAML.

`action: redact_detected` re-OCRs the page with `ocr_engine` (RapidOCR by
default), runs `detectors: [forms, regex]` (optionally `presidio`), and bars
each detected span inside the region. Detections are queued with
`auto_masked: true`. If the engine is unavailable or the OCR is weak, the
default `on_low_ocr: redact_all` falls back to a full-region bar; `review`
keeps the detections and flags the page, and `fail` raises. RapidOCR reads
printed text, not handwriting, so keep `redact_all` for handwritten notes.

`parse.fallback.mode: dynamic` redacts pages that recognition cannot match
(whole page by default, or `parse.fallback.region` in normalized target
points). Fallback and escalated pages set `review_required` in the manifest.

### Multi-page config

```yaml
version: 2
name: statement
reference:
  pdf: /path/to/statement.pdf
  dpi: 150
  pages: {summary: 1, transactions: 2, signature: 4}
recognition:
  ocr: auto              # auto | never | always
  ocr_engine: auto       # auto | native | tesseract | rapidocr
  ocr_min_chars: 20      # auto uses OCR below this many native characters
  ocr_language: eng      # Tesseract language code
  labels:                # visible top-band headings per page type
    summary: ["Account summary"]
    transactions: ["Transactions"]
    signature: ["Authorized signer"]
  rules:
    - page_type: summary
      text_any: ["Account summary"]
      text_none: ["Transactions"]
    - page_type: transactions
      text_any: ["Transactions"]
    - page_type: signature
      text_any: ["Authorized signer"]
  sequence:
    - page_type: summary
    - page_type: transactions
      repeat: true         # repeats anywhere, not just at the end
    - page_type: signature
      optional: true       # may be absent from shorter documents
  layout_fallback: true
  page_map: {2: transactions, 4: signature}   # manual page overrides
pii:
  detector: forms        # forms | regex | presidio
  language: en           # Presidio language
  model: en_core_web_lg  # optional spaCy model for Presidio
  min_confidence: 0.5    # optional candidate threshold
  scan_on_run: true      # queue candidates during `run`; never auto-apply
  entity_match_threshold: 0.8  # fuzzy cross-page name/org grouping
fields:
  - name: holder_name
    page_type: summary
    kind: text
    box: [230, 177, 300, 195]
    generator: {type: person_name, key: holder}
  - name: signature
    page_type: signature
    kind: region
    box: [232, 310, 500, 340]
    generator: {type: signature_scribble}
```

Fields apply to every target page recognized as their `page_type`; an explicit
`page:` pins the field to that target page. Pages with no matching type
or no applicable fields are recorded and normalized, but no fields are masked.
An unmatched page fails verification when the config has fields unless
`--allow-unrecognized` is passed. Unpinned fields whose page type is absent are
left unmasked with a warning; pass `--require-page-types` to make that a
verification failure. Fields shared by repeated page types reuse the same
deterministic value for the document.

Generators: `person_name`, `first_name`, `last_name`, `email`, `phone`,
`digits`, `date`, `address`, `street`, `city`, `state`, `zip`,
`city_state_zip`, `apt`, `initial`, `company`, `template`, `pick`, `constant`,
`blank`, `signature_scribble`. `separator: auto` / `format: auto` copy the
punctuation pattern from the original value.

A `key` is a document-scoped **entity key**. Fields sharing one keep first/last
and full names, email, phone, address components, company, dates and keyed
signatures consistent. Unkeyed fields stay independent. Dates render in each
field's own `format`, so one keyed date can be `03/15/1985` in one box and
`March 15, 1985` in another. `template` composes entity attributes:

```yaml
fields:
  - name: employee_first_name
    generator: {type: first_name, key: employee}
  - name: rehire_first_name
    generator: {type: first_name, key: employee}
  - name: rehire_representative
    generator:
      type: template
      key: employee
      template: "{last}, {first} · {email}"
```

Template attributes include `first`, `last`, `middle`, `full_name`, `email`,
`phone`, `address`, `street`, `city`, `state`, `zip`, `city_state_zip`,
`company`, `apt` and `date` (supports normal format specs such as
`{date:%m/%d/%Y}`).

## PII review

The `pii` stage proposes reviewable candidates from the OCR text and maps each
span back to word boxes:

```bash
fauxform pii --config form.yaml --input incoming.pdf --page 1
fauxform pii --config form.yaml --input incoming.pdf --page 1 --accept 1,3
fauxform pii --config form.yaml --input incoming.pdf --page 1 --detector presidio
fauxform pii --config form.yaml --input incoming.pdf --page 1 \
  --language fr --model fr_core_news_lg --min-confidence 0.6
```

The config `pii` block supplies the detector, language, model and threshold;
CLI/API options override it per call.

When `pii.scan_on_run` is true, `fauxform run` scans each page during normal
batch processing and writes candidates to `pii_queue.jsonl` in the run output
and to the manifest (`pages[].pii_candidates` and the top-level
`pii_candidates`). Nothing is applied to the config or the masked PDF; the
email in the example above stays visible until it is accepted. Review the queue
and accept explicitly:

```bash
fauxform run --config form.yaml --input incoming.pdf --out out
fauxform pii --config form.yaml --queue out/pii_queue.jsonl
fauxform pii --config form.yaml --queue out/pii_queue.jsonl --accept 1,3
```

The CLI writes the queue directly under `--out`. API runs write each job to
`<out>/<job_id>/`, so their queue is `<out>/<job_id>/pii_queue.jsonl`; pass that
job directory as `?out=DIR`. `GET /api/pii/queue?out=DIR` returns the rows for
the SPA, and `POST /api/pii/accept` accepts selected rows as fields.

Candidates carry three boxes in PDF points: `box_source` (raw input),
`box_target` (normalized page) and `box_ref` (reference page). Only `box_ref`
can become a field, so run detection with the config. Accepted candidates are
appended to the YAML with `source: auto_pii`, `pii_type`, `confidence` and a
generator (`email`, `phone`, `digits`, `date`, …). Accepted target scans get a
`page_type` and pin the detected `page`; reference scans fan out by page type.
Nothing is accepted automatically.

The `forms` detector also preserves the label that produced each candidate, and
the scan assembles an advisory entity dictionary (`entities` in the stage
result and manifest, plus `entity_key` annotations on queue rows). On the I-9
fixture it proposes one `employee` spanning the employee and rehire pages, one
`employer_rep` for both representative mentions, a separate `preparer`, a
separate other-last-name entity, and date/organization groups. Cross-page names
and organizations use normalized edit-distance matching; set
`pii.entity_match_threshold` (default `0.8`, `0`–`1`) to trade OCR tolerance
against false merges. The SPA shows these as review cards; accepting an entity
writes its candidates as fields with one shared `generator.key`. Suggested keys
are editable and never applied until accepted.

The default `forms` detector combines structured regexes with a form-label
pass, so labels such as "Last Name", "Address", "City or Town", "ZIP Code" and
"Signature of Employer" find adjacent values even when the value has no
intrinsic PII shape. `regex` is still available for unlabeled documents.

The optional Presidio detector needs its extra and a local spaCy model:

```bash
uv pip install -e 'packages/fauxform-pii[presidio]'
python -m spacy download en_core_web_lg
```

The SPA PII tab and `POST /api/pii` / `POST /api/pii/accept` expose the same
scan and explicit-accept flow. The tab can also load a run's `pii_queue.jsonl`
(for API jobs, from `<out>/<job_id>/`), matching the CLI `--queue` path.

## CLI

```
fauxform init    --pdf SAMPLE.pdf [--page 1] [--page-type NAME=PAGE ...] [--dpi 150] --out form.yaml
fauxform anchors --config form.yaml [--auto]
fauxform doctor  --config form.yaml --input FILE [--page N] [--page-map P=TYPE]
fauxform run     --config form.yaml --input DIR_OR_GLOB --out OUTDIR \
                 [--seed 1] [--limit N] [--dry-run] [--review] \
                 [--page-map P=TYPE,...] [--allow-unrecognized] \
                 [--require-registration] [--require-page-types]
fauxform stage   STAGE --config form.yaml --input FILE [--page N] [--out DIR] \
                 [--page-map P=TYPE,...] [--detector regex|forms|presidio]
fauxform stage   verify --input FILE --out RUN_OUT [--page N] [--output PDF]
fauxform pii     --config form.yaml --input FILE [--page N] \
                 [--detector regex|forms|presidio] [--language LANG] [--model MODEL] \
                 [--min-confidence N] [--accept N[,N]|all] [--json]
fauxform pii     --config form.yaml --queue FILE [--page N] [--accept N[,N]|all]
fauxform eval    REPORT_OR_DIR_OR_MANIFEST... [--out FILE] [--require-ok]
fauxform review  --out OUTDIR
fauxform serve   --config form.yaml [--port 8765]
```

Use `uv run fauxform ...`, `.venv/bin/fauxform ...`, or
`.venv/bin/python -m fauxform_cli ...`. The umbrella package keeps
`.venv/bin/python -m fauxform ...` working. `fauxform run` exits non-zero when a
document fails verification (including page-count drift, out-of-page field
boxes, and unmatched pages under the default strict policy), even though the
output PDF and manifest are still written. `--allow-unrecognized`,
`--require-registration` and `--require-page-types` relax or tighten the page
policy per run.

## Stage harness

Each pipeline stage can run on its own and return a JSON `StageResult` with
metrics, warnings and debug artifacts:

```bash
fauxform stage inspect   --input doc.pdf --out out/stages/inspect
fauxform stage preprocess --config form.yaml --input doc.pdf --page 1
fauxform stage recognize --config form.yaml --input doc.pdf --page 1
fauxform stage register  --config form.yaml --input doc.pdf --page 2
fauxform stage locate    --config form.yaml --input doc.pdf --page 2
fauxform stage mask      --config form.yaml --input doc.pdf --page 2 --out out/stages
fauxform stage verify    --input doc.pdf --out out/run
fauxform stage pii       --input doc.pdf --page 1
```

`preprocess`, `recognize`, `register`, `locate`, `mask` and `verify` work on
single pages and return JSON `StageResult` envelopes. `ocr` honors
`recognition.ocr`/`ocr_engine` (external engines are optional extras), and
`pii` maps candidate spans to raw/normalized/reference boxes; run it with a
config to make candidates field-ready. `stage preprocess` reports the detected
orientation/crop/deskew and the normalized page size without writing a PDF. See
`docs/architecture.md` for the stage table and roadmap.

Aggregate saved stage reports and run manifests:

```bash
fauxform eval out/stages --out out/eval.json
fauxform eval out/run out/stages --out out/eval.json
fauxform eval out/run --require-ok   # also fails document errors/verify failures
```

`eval` reports per-stage count, successes, elapsed time, warning count and
min/max/mean/sum for numeric metrics. For run manifests it summarizes document
and page counts, field statuses, recognition methods, page types, unmatched
pages, verification pass rate and registration inlier ratios. `--require-ok`
makes it usable as a CI gate for failed stages, document errors and failed
verification.

Labeled page-type and field-box scoring is deferred until real labeled fixtures
exist; the aggregation path stays deliberately narrow.

## API and UI

The FastAPI backend is `fauxform-api`:

```bash
uv run fauxform-api --config examples/form4471c.yaml --port 8765
# or
uv run fauxform serve --config examples/form4471c.yaml --port 8765
```

It binds `127.0.0.1` only and serves **API routes only**: `GET /` returns a
small JSON hint, not a page. The UI is the alpha React/Vite app in `apps/web`,
which runs as a separate dev-server process and proxies `/api` to the backend.

`apps/web` implements the wizard Document → Template → Fields → Run → Review,
with page-type field routing, new-project creation, PII acceptance, live
batch polling, field-crop review and a full-page before/after inspector.

```bash
# Terminal 1 — backend
uv run fauxform serve --config examples/form4471c.yaml --port 8765

# Terminal 2 — UI
pnpm --dir apps/web install
pnpm --dir apps/web run dev
# open http://127.0.0.1:5173
```

Vite proxies `/api` to port 8765. Override with
`VITE_API_TARGET=http://127.0.0.1:8766`. See `apps/web/README.md` for routes,
commands and the alpha scope.

The SPA covers the editor workflow:

- **New project** — pick a reference PDF, declare its page types (one row per
  distinct layout, defaulting to a single `page_1`), name the project and choose
  where the YAML is written (beside the PDF by default). No existing config is
  needed.
- **Template / Fields** — draw / move / resize boxes on the rendered page, edit
  name, kind, generator and options, save to YAML.
- **Run** — pick inputs, seed and output dir, watch the batch complete document
  by document.
- **Review** — full-width table of before/after crops with per-field checkboxes
  and a reviewed counter.
- **PII** — scan the current page with `forms` (form labels plus regex), plain
  regex or optional Presidio, or load a run's `pii_queue.jsonl` (API jobs keep
  it in `<out>/<job_id>/`); inspect candidate crops and explicitly accept
  selected candidates into the config.

To exercise multi-page routing immediately (from the repo root):

```bash
python samples/make_samples.py
uv run fauxform stage recognize \
  --config examples/multipage/multipage.sample.yaml \
  --input samples/multipage_statement.pdf --page 1
```

API routes: `/api/projects` (POST creates and activates a config for a PDF;
409 when the target exists unless `overwrite` is set), `/api/config` (`?path=`
reads a specific config; POST saves and activates it; with no path and no active
config it returns `path: null`), `/api/pdfinfo`, `/api/pdfs`, `/api/page`,
`/api/crop`, `/api/pii`, `/api/pii/accept`, `/api/pii/queue`, `/api/run`,
`/api/run/{job_id}`, `/api/job/{job_id}/cancel`, `/api/manifest`.
CORS is configured for the Vite dev server on `http://localhost:5173`.

The API is a single-user loopback tool with no authentication and no filesystem
allowlist. Clients that can reach the port can read/write any path the process
can access (config, PDF, output directory and queue parameters). Do not bind it
to a non-loopback interface or expose it through a proxy; run it as an
unprivileged user or container with only the needed directories mounted when
stronger isolation is required.

## Manifest record

```json
{"manifest_version":2,"input":"statement.pdf","input_path":"/abs/statement.pdf",
 "output":"statement.masked.pdf","seed":7,"page_count":4,
 "pages":[{"page":1,"page_type":"summary","status":"masked",
           "recognition":{"method":"rule","confidence":1.0,
                          "text_source":"native","ocr_engine":null},
           "preprocess":{"rotation_deg":0,"crop_box":[66,39,310,749],
                         "deskew_deg":0.0,"perspective_quad":null,
                         "source_width":612,"source_height":792,
                         "normalized_width":244,"normalized_height":710},
           "reference_page":1,
           "registration":{"inliers":0.98,"inlier_count":412,"inlier_ratio":0.98,
                           "scale":0.9999,"angle_deg":-0.01,"method":"similarity",
                           "warning":null},
           "deskew":null,
           "fields":[{"name":"holder_name","page":1,"page_type":"summary",
                      "reference_page":1,"kind":"text",
                      "box_ref":[218,186,420,204],
                      "box_target":[152,147,354,165],
                      "box_source":[218.1,186.2,420.0,204.0],
                      "old_text":"Kaleb Smith","new_text":"Jordan Alvarez",
                      "generator":"person_name","status":"replaced",
                      "anchor_score":null}],
           "verify":{"ok":true,"old_removed":true,"changed_outside_fields":0.0,
                     "fields_checked":1,"fields_failed":0,"errors":[],
                     "status":"ok"},
           "warnings":[]}],
 "fields":[{"name":"holder_name","page":1,"page_type":"summary",
            "new_text":"Jordan Alvarez","status":"replaced"}],
 "pii_candidates":[],
 "registration":{"inliers":0.98,"scale":0.9999,"angle_deg":-0.01,
                 "method":"similarity"},
 "deskew":[],
 "sanitize":{"metadata_removed":true,"xmp_removed":true,
             "attachments_removed":[],"annotations_removed":0,
             "widgets_removed":0,"links_preserved":2,
             "raster_links_restored":1},
 "verify":{"ok":true,"old_removed":true,"changed_outside_fields":0.0,
           "fields_checked":1,"fields_failed":0,"errors":[]},
 "warnings":[]}
```

`pages` is the authoritative per-page record. The top-level `fields`,
`registration`, `deskew`, `sanitize`, `pii_candidates`, `verify` and `warnings`
keys are compatibility views used by `review.html` and the SPA; `fields`
is the flattened per-page list. Boxes are PDF points; for a model working in
pixels, `px = pt * dpi / 72`.

Useful queries:

```bash
jq -c 'select(.verify.old_removed == false)' masked/manifest.jsonl
jq -r 'select(.warnings|length>0) | "\(.input): \(.warnings|join("; "))"' masked/manifest.jsonl
jq -r '.fields[] | select(.status|test("raster")) | .name' masked/manifest.jsonl
```

## Development

```bash
uv sync
.venv/bin/python -m pytest -q      # root integration + package-local tests
.venv/bin/ruff check .             # lint + import order
```

Commit messages follow Conventional Commits and releases use Commitizen
semantic versioning. Install the prek Git hooks and run them with:

```bash
uv run prek install        # pre-commit + commit-msg hooks
uv run prek run --all-files
uv run cz commit           # guided Conventional Commit
uv run cz bump             # semver release: package versions, uv.lock, changelog, tag
```

Package-local tests live under `packages/<name>/tests/`; root `tests/` covers
cross-package behavior. Coverage worth knowing about: text-path round-trip (old
value gone, rules intact), scan-path ink masking, registration against a known
affine, banded region redaction (signature gone, rule kept), signature
replacement, transform map/unmap round-trips, crop/orientation detection,
deskew at 3° (straighten / rotate-back / off), end-to-end page crop on text and
raster pages, quarter-turn orientation correction, config parsing, multi-page
routing/repeated page types/mixed text+raster order, per-page manifest
verification, hybrid scan patch verification, AcroForm widget removal, page-count
and out-of-range verification failures, and stage mask/verify/preprocess.

The target architecture and remaining pipeline phases are in
`docs/architecture.md`.

### README screenshots

The screenshots and brand assets are reproducible. The capture script builds a
clean demo workspace (on macOS `/Users/Shared/fauxform-demo`, elsewhere a temp
directory), generates fixtures and runs for the I-9 and notes-packet examples,
starts the API and Vite dev server, drives headless Chromium over the DevTools
protocol and writes 2× PNGs to `docs/screenshots/`:

```bash
node scripts/capture_screenshots.mjs
```

It needs `.venv` from `uv sync`, installed `apps/web` dependencies
(`pnpm --dir apps/web install`), and a Chromium/Chrome binary (set
`CHROMIUM_BIN` or use Playwright's cached Chromium). Regenerate the banner from
the SVG source with:

```bash
rsvg-convert -z 2 docs/assets/banner.svg -o docs/assets/banner.png
```

## Limits

See `docs/NOTES.md`. The ones that matter in practice:

- Registration is a similarity, not a homography — strong keystone/curl shows up
  as a low inlier ratio and a warning.
- Raster replacement type on *deskewed* scans can come out larger than the
  original; the straight-page case is guarded by a test.
- Page recognition uses rules, bookmarks/page labels, visible heading aliases, a
  whole-document sequence alignment and an ORB layout fallback. OCR requires the
  optional `tesseract` or `rapidocr` extra; without one, `ocr: auto` falls back
  to native text with a manifest warning. Layout fallback compares a normalized
  page raster with each reference page and is only used for pages that rules,
  headings and sequence leave unresolved. There is no trained NLP classifier:
  recognition stays deterministic and offline, so ambiguous forms need rules,
  bookmarks/page labels, headings, a sequence or `page_map`.
- Text-layer pages are never deskewed; applying it would require rasterization.
  Their boxes already follow registration. Image-only orientation uses the
  optional Tesseract OSD extra in `fauxform-preprocess`; without it those pages
  keep their original orientation.
- Fields shared by repeated page types reuse one generated value. Add distinct
  per-page field definitions if a repeated page needs different values.
- PII candidates map to OCR word boxes. Text-layer masking replaces the whole
  span containing the value, so a PII value embedded in a larger sentence can
  take surrounding text with it; review the candidate crop before accepting.
- Blank fields are not detected as blank; a field with no old value is filled
  like any other.
- AcroForm support is field-box scoped: widgets intersecting a configured field
  are deleted explicitly, and output sanitization removes every remaining
  widget. The masked PDF is not an interactive form.
- Field boxes that fall completely outside the target page fail verification
  instead of reporting a successful no-op.
- The API is backend-only; `GET /` returns a JSON hint, not a page. Run
  `pnpm --dir apps/web run dev` for the UI. `fauxform serve` alone does not
  give you an editor.

## License

MIT — see [LICENSE](LICENSE).
