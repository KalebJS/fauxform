# Using formmask end to end

This guide follows one complete pass: install, create a template from a
representative PDF, draw the fields, smoke-test, run a batch, review the
output, and iterate. It covers both front ends — the React SPA and the CLI —
which drive the same pipeline and produce the same artifacts.

If you only need the command list, see the [CLI section](../README.md#cli). For
the pipeline internals, see [architecture.md](architecture.md).

## What formmask produces

For a family of identical-layout PDFs (forms, statements, letters), formmask
writes:

- `<input stem>.masked.pdf` — the input with every configured value replaced
  in place by a plausible fake.
- `manifest.jsonl` — one record per document with per-page recognition,
  preprocessing, registration, field values, verification and sanitization
  details. This is the ground-truth file for scoring predictions.
- `review.html` — a self-contained review page (CLI `--review`, or
  `formmask review`).
- `pii_queue.jsonl` — optional PII candidates when `pii.scan_on_run` is on;
  rows carry advisory `entity_key`/`entity_role` annotations, and the manifest
  keeps the full `entities` dictionary.

Everything is local. There is no network access at runtime, no CDN assets and
no downloaded fonts.

For realistic test material, see
[`examples/real_forms/README.md`](../examples/real_forms/README.md). Those
fixtures are built from pinned public-domain IRS/USCIS templates and include
dense text layers, hybrid text/image pages, two value variants per form, and a
six-case W-9 transform set (scale, rotation, noise, and combinations) plus an
I-9 scan.

## Before you start

From the repository root:

```bash
uv sync                       # Python workspace, dev tools and the `formmask` command
pnpm --dir apps/web install   # only if you will use the SPA
```

Optional extras:

```bash
uv pip install -e 'packages/formmask-ocr[tesseract]'   # needs a local tesseract binary
uv pip install -e 'packages/formmask-ocr[rapidocr]'
uv pip install -e 'packages/formmask-pii[presidio]'    # plus a local spaCy model
```

Without an OCR extra, `recognition.ocr: auto` falls back to native PDF text
with a manifest warning, and image-only pages keep their original orientation.

Two path rules matter:

- `reference.pdf` and config paths resolve against the **process working
  directory**. Run formmask from the repo root or use absolute paths.
- Anchor `patch` paths resolve against the **config file's directory**.

Commands below use `formmask`; the equivalent forms are
`uv run formmask ...` and `.venv/bin/formmask ...`.

## The two front ends

| | SPA | CLI |
|---|---|---|
| Editing fields | draw/move/resize on the page | edit YAML by hand |
| Running | background jobs with live progress | synchronous batch |
| Review | crops, page inspector, PII queue | `review.html`, `manifest.jsonl`, `formmask eval` |
| Best for | building and tuning a template | automation, CI, diagnostics |

Both use the same config, runner and manifest. A template built in one is
usable in the other.

---

## 1. Start the API and SPA

```bash
# Terminal 1 — API (loopback only)
uv run formmask serve --config examples/form4471c.yaml --port 8765

# Terminal 2 — SPA
pnpm --dir apps/web run dev        # http://127.0.0.1:5173
```

The API is backend-only: `GET /` returns a JSON hint, not a page. The SPA is a
separate Vite process and proxies `/api` to port 8765. Use
`VITE_API_TARGET=http://127.0.0.1:8766 pnpm --dir apps/web run dev` when the
API runs on another port.

Starting the server **without** `--config` is valid. When no config is active,
`GET /api/config` returns `path: null` and the SPA shows the new-project flow.

The API binds `127.0.0.1` only and has no authentication or filesystem
allowlist. Any client that can reach the port can read and write any path the
process can access. Do not expose it through a proxy or a non-loopback
interface.

## 2. Document — establish the template

This step answers one question: **which PDF is representative of the family?**

- **Open an existing config** by typing its path and pressing Load, or
- **New project**: choose the reference PDF (typed or discovered by scanning a
  directory), project name, config file, DPI and page types.

`POST /api/projects` scaffolds a config beside the PDF:

```yaml
version: 2
name: acct
reference:
  pdf: /path/to/one.pdf
  dpi: 150
  pages:
    page_1: 1
defaults:
  search_radius: 60
  min_anchor_score: 0.72
fields: []
```

A single-page form is one page type. For a multi-page document, add one row per
distinct layout and map each page type to its reference page. If the target
already exists, the UI asks before overwriting. Page types are not fixed at
creation: the Template step can add, rename, retarget and remove them later,
and the Document page links straight to that editor.

Each page type's reference page is its **coordinate system**. Field boxes are
authored in that page's PDF points (top-left origin, y down), and every target
page is registered against the reference page for its recognized type.

Legacy version 1 configs are rejected. Convert `reference.page: N` to
`reference.pages: {page_1: N}` and give every field `page_type: page_1`; keep
explicit `page` pins where the field should apply to one target page only.

### Freeform notes pages

A handwritten notes page can be masked without drawing every field. Give its
page type a parse policy:

```yaml
parse:
  pages:
    notes:
      mode: dynamic
      action: redact_all
      redaction_style: bar
      region: [36, 90, 576, 740]  # reference-page points, below the header
  fallback:
    mode: off
```

`redact_all` redacts the whole region, then draws a visible black bar. Static
fields outside the region (for example a printed date and signature on the
first notes page) still mask normally. A continuation notes page needs no
static fields; sequence repeat routes the `notes` page type to every repeated
page and each one gets its own bar. Printed continuation headers can also route
pages before sequence inference:

```yaml
recognition:
  labels:
    notes: ["Notes", "Additional information"]
```

`Notes (continued)`, `Notes cont.` and `Additional information` all match the
`notes` page type; body text is never inspected.

Set `region` outside all static fields. The run fails closed if a static field
intersects the region on the reference page, or after registration on a target
page, or if a configured region cannot be mapped because registration quality
is poor. Omit `region` only when the page type has no static fields; that
redacts the whole normalized page.

`parse.fallback.mode: dynamic` handles pages that recognition cannot match by
redacting the whole page (or `parse.fallback.region` in normalized target
points). Fallback pages are marked `review_required` in the manifest and do
not trigger the normal unmatched-page failure.

#### Detected notes

For typed or mixed notes, `action: redact_detected` runs the detector union and
bars each detected span instead of the whole region:

```yaml
parse:
  pages:
    notes:
      mode: dynamic
      action: redact_detected
      redaction_style: bar
      region: [36, 90, 576, 740]
      ocr: always                  # force OCR even when the header has text
      ocr_engine: rapidocr
      detectors: [forms, regex]    # presidio is optional
      types: [person, phone, email, ssn, account, date, address]
      min_confidence: 0.65
      min_ocr_confidence: 0.75
      on_low_ocr: redact_all
  fallback:
    mode: off
```

`ocr: always` matters for a hybrid page: the printed header can give enough
native text to skip recognition OCR, while the handwritten body still needs
OCR. Detected spans become ephemeral `blank` fields with `source: runtime_pii`
and the policy bar style, and appear in `pii_queue.jsonl` with
`auto_masked: true`, `parse_action` and `page_type`. RapidOCR is printed-text
OCR, not handwriting recognition. If the engine is unavailable, the region has
no words, the median confidence is below `min_ocr_confidence`, or the region
has ink but fewer than `min_ocr_words`, the default `on_low_ocr: redact_all`
discards detection and bars the whole region. `review` keeps the detections and
flags the page; `fail` raises. Use `redact_all` for handwriting.

Runnable fixtures and configs are under `examples/notes/`; see its README for
the base, long, header and fallback variants. From the repo root:

```bash
python samples/make_samples.py
formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_long.pdf --out /tmp/fm_notes --seed 7 --review
```

## 3. Template — routing and preprocessing

For a one-page form this is mostly a review. For multi-page documents it is
where recognition is configured:

- **Page types** and their reference pages, with field counts. Add a page type
  for any as-yet-unlabeled reference page; rename one to re-key its fields and
  recognition references; remove one to drop its fields and routing entries.
- **Recognition**: text rules (`text_any` / `text_none`), visible heading aliases
  (`labels`, for example `notes: ["Notes", "Additional information"]`), document
  sequence (including `repeat` and `optional`), page-map overrides, OCR policy,
  and the ORB layout fallback.
- **Preprocessing**: orientation, opt-in perspective correction, content crop,
  raster deskew, margin.
- **PII policy**: detector, language/model, confidence threshold,
  `entity_match_threshold`, `scan_on_run`.
- **Defaults** are shown for reference.

Recognition is deterministic and offline. The cascade is: `page_map` overrides
→ text rules → PDF bookmarks/page labels → visible headings (`labels`) →
whole-document sequence alignment → single-template fallback → ORB layout
fallback. Pages that cannot be matched are normalized but get no fields; with
fields configured, an unmatched page fails verification unless
`--allow-unrecognized` is passed.

`recognition.labels` maps each page type to printed top-band headings. Matching
ignores case and punctuation, accepts `Notes (continued)` / `Notes cont.` as a
continuation of `Notes`, and only looks at the first few lines (top ~20%) of the
page, so body text cannot route a page. Page labels follow the same idea: short
types such as `A-1` require an exact match, while names of four or more
characters allow a `continued` prefix.

Save writes the whole raw config, replacing only the sections the UI edits, so
`reference.pages`, anchors, defaults, PII settings and unknown keys survive.

## 4. Fields — draw and configure the mask targets

This is the main authoring screen.

1. Choose a page type; the annotator shows that type's reference page.
2. Draw boxes; move and resize them. The live `Box (pt)` readout is the guard
   against coordinate mistakes.
3. For each field, set:
   - **name** and **kind** — `text`, `blank`, `region` (signatures, stamps) or
     `overlay_image`.
   - **target** — a `page_type`. The field applies to every target page
     recognized as that type; an explicit `page` is a target-page pin. The box
     stays authored on the page type's reference page even when the field targets
     another output page.
   - **box** in PDF points.
   - **generator** and options: `person_name`, `first_name`, `last_name`,
     `email`, `phone`, `digits` (groups/separator), `date` (format/age range),
     `address`, `street`, `city`, `state`, `zip`, `city_state_zip`, `apt`,
     `initial`, `company`, `template`, `pick`, `constant`, `blank`,
     `signature_scribble`.
   - **entity key** — fields sharing one key keep first/last/full names, email,
     phone, address components, company and dates consistent. Keyed
     `signature_scribble` regions share one signature. The key field filters
     keys already accepted in the config as you type. Leave a different key in
     place to create a new entity, or clear the key so the field generates its
     own values. Dates keep one canonical value but render in each field's own
     format.
     `template` composes entity attributes, for example `{last}, {first}` or
     `{full_name}, HR Manager`; `{date:%m/%d/%Y}` formats the shared date.
   - font size, verification toggle, and `erase_graphics` for region fields.
4. Add at center, sort, duplicate, delete or clear as needed.

Useful shortcuts: **Ctrl/Cmd+S** saves; **Esc** clears the selection;
**Delete/Backspace** removes the selected field when focus is not in an input.

### PII candidates

The **PII** tab scans the current reference page (`forms` by default: form
labels plus structured regexes; `regex` and the optional Presidio detector are
also available) and shows candidate crops with confidence and type. Select the
ones that should become fields and accept them. Accepted candidates are appended
to the YAML with `source: auto_pii`, `pii_type`, `confidence` and a matching
generator. Nothing is ever accepted or masked automatically.

`forms` uses the form's own labels, so it can find values that generic
detectors miss: names, street addresses, apartment numbers, cities, states,
ZIP codes, comb-spaced SSNs, signature/representative names and employer
details. `regex` stays useful for plain documents with structured identifiers;
Presidio remains an optional extra for name detection in unlabeled prose.

The scan uses the in-memory PII policy even when the config is dirty. Accepting
is blocked while field changes are unsaved, because it writes the YAML on disk.

The `forms` detector also records the label behind each value. The scan uses
those labels, page blocks and matching original values across pages to suggest
an entity dictionary: for example one `employee` spanning an employee page and
a rehire page, a separate `preparer`, one `employer_rep`, an organization, and
grouped dates. Suggestions appear as review cards with a key field that
filters accepted keys as you type. Type a new key (the card marks it as new)
and press Enter to use it; accepting the card appends its field-ready members
with that shared `generator.key`. Cross-page names and organizations use
normalized edit-distance matching, controlled by `pii.entity_match_threshold`
(default `0.8`); lower it to tolerate more OCR noise, raise it to avoid false
merges. Nothing is linked or applied until accepted.

### Anchors

Anchor patches refine box placement on scanned pages. Auto-cropping is
CLI-only for now:

```bash
formmask anchors --config form.yaml --auto
```

This assigns missing anchors, crops the patches and updates the YAML in place.

### Saving

There is no Save As: Save writes the path that was loaded. Unsaved edits are
kept while navigating, warn on unload, and **block Run**, because the batch
runner always reads the YAML on disk.

## 5. Run — smoke test, then batch

The Run step configures and starts the background job:

- **Scan directory** for input PDFs and tick the ones to process. Masked outputs
  are excluded and the reference PDF is marked.
- **Seed** and **output directory**.
- **Policy**:
  - *Accept unrecognized pages* — match the CLI `--allow-unrecognized`.
  - *Require registration* — fail field pages that fall back to identity.
  - *Require page types* — fail when a configured page type is absent
    instead of leaving its fields unmasked with a warning.

Use **Test reference** for a one-file smoke test and **Run selected** for the
batch. Progress is polled per document and shows status, field count, warnings,
elapsed time and errors. Cancel is available while the job is running.

The API rejects a batch with no fields unless `pii.scan_on_run` is enabled, so
an empty template cannot produce a meaningless run.

### Where API output goes

Each API job writes to its own directory:

```
<out>/<job_id>/<stem>.masked.pdf
<out>/<job_id>/manifest.jsonl
<out>/<job_id>/pii_queue.jsonl        # when pii.scan_on_run is true
```

An append-only history is kept in `<out>/manifest.jsonl`, and first-run outputs
are copied to `<out>/` without overwriting earlier files. The job directory is
the authoritative output.

Job states are `queued`, `running`, `done`, `verify-failed`, `needs-review`
(some inputs failed but others produced output), `cancelled` and `error`.
`needs-review` is terminal: inspect the document errors and review the
successful results.

## 6. Review — verify the synthetic data

The Review step loads a run directory's `manifest.jsonl`. It has three modes
plus a summary:

- **Summary** — documents, pages/fields, verification pass rate, unmatched
  pages, warnings and field status counts.
- **Field crops** — before/after images for every field (`box_source` vs
  `box_target`), status filters, “hide reviewed,” per-field checkboxes and a
  reviewed counter. Reviewed state is remembered per run.
- **Page inspector** — full-page before/after views with independently
  toggleable boxes and labels, plus recognition, reference page, registration
  inliers/scale/angle, deskew and verification metrics, and raw page JSON.
- **PII queue** — reads the run's `pii_queue.jsonl` (for API jobs, from
  `<out>/<job_id>/`), filters candidates and accepts selected rows into the
  run config.

Failures are actionable: inspect the field status (`not-located`,
`outside-page`, `page-type-mismatch`, `registration-failed`, …), fix the box or
routing, save, and rerun.

The CLI equivalent is `review.html`:

```bash
formmask run --config form.yaml --input incoming --out masked --seed 7 --review
formmask review --out masked          # regenerate later
```

## 7. CLI workflow

The same arc without the SPA:

```bash
# 1. Optional template scaffold (the SPA New project does this via the API)
formmask init --pdf one.pdf --out acct.yaml
# Multi-page: one row per distinct layout
formmask init --pdf doc.pdf --out doc.yaml \
  --page-type summary=1 --page-type transactions=2

# 2. Optional anchors
formmask anchors --config acct.yaml --auto

# 3. Diagnose routing, registration and anchor scores without writing
formmask doctor --config acct.yaml --input one.pdf

# 4. Smoke test
formmask run --config acct.yaml --input one.pdf --out /tmp/smoke --seed 1 --review

# 5. Batch
formmask run --config acct.yaml --input ./incoming --out ./masked --seed 7 --review
```

CLI runs write directly under `--out` (not a job subdirectory) and support
`--limit`, `--dry-run`, `--page-map PAGE=TYPE`, `--allow-unrecognized`,
`--require-registration` and `--require-page-types`. `run` exits non-zero when
a document fails verification even though the PDF and manifest are still
written.

PII review:

```bash
formmask pii --config form.yaml --input incoming.pdf --page 1
formmask pii --config form.yaml --input incoming.pdf --page 1 --accept 1,3
formmask pii --config form.yaml --queue masked/pii_queue.jsonl --accept all
```

Accepted candidates are appended to the YAML; detection never changes a masked
PDF by itself.

## 8. Debugging single stages and aggregating quality

Run one stage and inspect its JSON `StageResult` (`data`, `metrics`,
`warnings`, `artifacts`, `elapsed_s`, `error`):

```bash
formmask stage inspect    --input doc.pdf --out out/stages/inspect
formmask stage preprocess --config form.yaml --input doc.pdf --page 1
formmask stage recognize  --config form.yaml --input doc.pdf --page 1
formmask stage register   --config form.yaml --input doc.pdf --page 2
formmask stage locate     --config form.yaml --input doc.pdf --page 2
formmask stage mask       --config form.yaml --input doc.pdf --page 2 --out out/stages
formmask stage verify     --input doc.pdf --out out/run
formmask stage pii        --input doc.pdf --page 1
```

Aggregate saved stage reports and run manifests for a health check or CI gate:

```bash
formmask eval out/stages --out out/eval.json
formmask eval out/run out/stages --out out/eval.json
formmask eval out/run --require-ok      # fails on stage errors, doc errors or failed verification
```

## 9. The expected iteration loop

Getting a template right is iterative:

1. Draw the obvious fields and run **Test reference**.
2. Review field crops and page metrics.
3. Fix boxes, generators, page pins or routing rules.
4. Re-run the single file until verification is clean.
5. Run the batch; review crops and any unmatched-page or registration warnings.
6. Accept PII candidates into the config and decide whether to re-run with them.
7. Finish when every document verifies, page types are matched, and the review
   crops show plausible replacements. The manifest is now the ground truth for
   scoring predictions.

## 10. Guardrails and limits

- **Local only.** The API is a single-user loopback tool; keep the loopback
  bind and do not expose it.
- **The SPA needs Vite.** The built bundle is not served by FastAPI.
- **Text pages are never flattened.** Redaction removes the selected characters
  with `fill=False` and re-inserts at the first glyph's baseline, so form rules
  survive. Text pages are also not deskewed; that would require rasterization.
- **The output is sanitized.** Metadata/XMP, embedded files, widgets and
  non-link annotations are removed. The result is not an interactive form;
  link annotations and page labels survive.
- **Registration is a similarity, not a homography.** Strong keystone/curl
  shows up as a low inlier ratio and a warning.
- **Blank fields are still filled.** A field with no old value is not detected
  as blank.
- **Repeated page types share values.** fields on a repeated page type reuse
  one generated value per document; add per-page field definitions when a page
  needs a different value.
- **PII masking replaces only the characters inside the field box.** A value
  embedded in a larger sentence leaves the surrounding text; review the
  candidate crop before accepting.
- **Out-of-page boxes fail verification** instead of silently doing nothing.
- **Page policy is strict by default.** Unmatched pages fail when fields are
  configured; absent page types warn unless `--require-page-types` is set,
  and identity registration warns unless `--require-registration` is set.

## Where to read more

- [README](../README.md) — install, config reference, CLI, API routes, manifest
  schema and limits.
- [architecture.md](architecture.md) — pipeline, stage table, page flow and
  roadmap.
- [NOTES.md](NOTES.md) — measured masking/deskew rationale and known limits.
- `packages/*/README.md` — per-package responsibilities and tests.
