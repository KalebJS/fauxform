# formmask pipeline architecture

Status: **recognition landed**. `formmask run` executes `DocumentPipeline`:
per-page `PageTransform` (orientation, perspective, content crop, raster
deskew), a
whole-document recognition pass (page-map override → rules → bookmark/page
label → sequence alignment → ORB layout fallback → single-template), per-page
registration against the
recognized page type's reference page, page-level masking, all-page verification
and manifest v2. Native PyMuPDF text is the default; Tesseract and RapidOCR are
optional OCR adapters. PII candidates map to OCR word boxes, optional Presidio
detection is available, and explicitly accepted candidates become config fields.

## Package map

```
formmask-core          config, rendering, geometry, cache, manifest, stage contracts
formmask-generators    deterministic values and signatures
formmask-registration  ORB registration + anchor search
formmask-preprocess    orientation, perspective, content crop, deskew, transforms
formmask-ocr           native text + Tesseract/RapidOCR adapters + OCR policy
formmask-pages         page templates, rules, sequence alignment, ORB layout fallback
formmask-pii           PII candidates, box mapping, Presidio, field acceptance
formmask-masking       text/raster masking engine
formmask-pipeline      batch runner, stage registry, document orchestrator, review, eval
formmask-api           FastAPI backend
formmask-cli           `formmask` command
formmask               umbrella package
```

Dependency direction:

```
core                  (leaf)
generators            (leaf)

registration          → core
preprocess            → core
ocr                   → core
pii                   → core
pages                 → core + registration
masking               → core + generators + registration
pipeline              → core + masking + preprocess + ocr + pages + pii
api / cli             → pipeline
```

## Stage contract

Every stage returns the same envelope:

```python
StageResult(
    stage="recognize",
    ok=True,
    data={...},          # JSON-serializable domain output
    metrics={...},       # confidence, counts, timings, warnings
    warnings=[...],
    artifacts=[Artifact(...)],
    elapsed_s=0.04,
    error=None,
)
```

`PipelineContext` supplies explicit inputs: input PDF, output directory,
optional config and config directory, seed, page, and debug directory. No stage
reads process-global state.

The registry lives in `formmask_pipeline.registry`:

| Stage | Status | Purpose |
|---|---|---|
| `inspect` | working | page count, sizes, labels, text preview |
| `preprocess` | working | orientation, auto/manual perspective, content crop, raster deskew, `PageTransform` |
| `ocr` | working | native text/words; Tesseract/RapidOCR when configured |
| `recognize` | working | page-map override, rules, PDF bookmarks/page labels, document sequence alignment, ORB layout fallback, single-template fallback |
| `register` | working | ORB registration against the chosen reference page |
| `locate` | working | field boxes through registration and anchors |
| `pii` | working | PII candidates with raw/normalized/reference boxes; regex or optional Presidio |
| `mask` | working | mask one page into a new PDF through the shared engine |
| `verify` | working | verify a run's manifest and masked output, all pages |

Run one stage directly:

```bash
formmask stage inspect    --input doc.pdf --out out/stages/inspect
formmask stage recognize  --config form.yaml --input doc.pdf --page 1
formmask stage register   --config form.yaml --input doc.pdf --page 1
formmask stage locate     --config form.yaml --input doc.pdf --page 1
formmask stage mask       --config form.yaml --input doc.pdf --page 1 --out out/stages
formmask stage verify     --input doc.pdf --out out/run
formmask stage pii        --input doc.pdf --page 1
formmask pii              --config form.yaml --input doc.pdf --page 1 --accept 1
```

Every stage can write `<stage>_report.json` into the output directory. The same
registry backs `GET /api/stages` and `POST /api/stage/{stage}` in the FastAPI
app.

## Alpha React UI

`apps/web` is the first React/Vite implementation of the planned wizard. It is a
dev-server app for now (Vite on `127.0.0.1:5173`, `/api` proxied to the FastAPI
process); the inline workbench at `/` remains the fallback.

| Step | Alpha coverage |
|---|---|
| Document | config path switch, reference PDF, page sizes/thumbnails |
| Template | page types, editable OCR/rules/sequence/page-map, preprocess and PII policy |
| Fields | draw/move/resize on the reference page, v1 target `page` + v2 `page_type`, generator options, PII scan/accept, save |
| Run | input scan, test one/batch, poll, cancel, per-doc status |
| Review | before/after crops with filters and reviewed state; full-page before/after with field overlays and page metrics |

Two additive API routes support it: `GET /api/pdfinfo?pdf=` (page geometry) and
`GET /api/config?path=` (load and activate a config). Saving posts the whole raw
config, replacing edited `fields`/`recognition`/`preprocess` sections and
preserving `reference.pages`, PII settings, anchors and unknown keys.

Deferred: anchor auto-crop UI, production static serving, per-stage debug
screens, evaluation dashboard.

## Config v2 target

```yaml
version: 2
name: statement
reference:
  pdf: statement.pdf
  dpi: 150
  pages:
    summary: 1
    transactions: 2
    signature: 3

recognition:
  ocr: auto              # auto | never | always
  ocr_engine: auto       # auto | native | tesseract | rapidocr
  ocr_min_chars: 20
  ocr_language: eng      # Tesseract language code
  rules:
    - page_type: summary
      text_any: ["Account summary"]
      text_none: ["Transactions"]
    - page_type: transactions
      text_any: ["Transactions", "Beginning balance"]
  sequence:
    - page_type: summary
    - page_type: transactions
      repeat: true
    - page_type: signature
      optional: true
  page_map: {2: transactions}   # explicit target-page overrides
  layout_fallback: true
  min_confidence: 0.6

preprocess:
  auto_rotate: true
  crop: content
  deskew: straighten
  perspective: true          # auto-detect page corners on raster pages
  # perspective_quad: [80, 60, 520, 100, 560, 740, 40, 700]  # manual override
  margin_pt: 6

pii:
  detector: regex        # regex | presidio
  language: en           # Presidio language
  model: en_core_web_lg  # optional spaCy model
  min_confidence: 0.5    # optional candidate threshold
  scan_on_run: true      # queue candidates during `run`

fields:
  - name: holder_name
    page_type: summary
    kind: text
    box: [218, 186, 420, 204]
    generator: {type: person_name, key: holder}
```

v1 configs are upgraded internally to a single `page_1` template. Field boxes
remain in reference-page PDF points. A v2 field without `page` applies to every
target page recognized as its `page_type`; an explicit `page` pins it to that
target page.

v1 configs default `preprocess.crop` to `off` so existing layouts keep their
page geometry; v2 configs default to `content`. Set `preprocess.crop` explicitly
to override either default. Orientation and raster deskew are still applied.

`crop` and `deskew` coerce common spellings: booleans (`false` disables,
`true` selects the default), `auto`, and case-insensitive names. `defaults.crop`
and `defaults.deskew` are fallbacks for absent or null `preprocess` keys; the
`preprocess` block wins.

## Document flow

```
Input PDF
  → inspect metadata/native text
  → preprocess each page: orientation → content crop → raster deskew
  → OCR when native text is missing/short, always, or never (config)
  → recognize the whole document:
       page_map → rules → bookmark/label → sequence → ORB layout → single-template
  → resolve the matched reference page template
  → select v2 fields by page_type (v1 fields by page number; explicit page pins)
  → register the normalized target page to that reference page
  → resolve field boxes through registration and anchors
       (box_target = normalized; box_source = raw input page)
  → mask the page with the text-layer or raster engine
       text pages: edit in the raw frame, then apply /Rotate and /CropBox
       raster pages: edit the normalized raster and replace the page
  → defer raster page replacement, then apply in reverse page order
  → verify every page (old text/widgets gone, field ink changed, outside diff)
  → write output PDF, manifest v2, review assets
```

`PageTransform` maps source displayed-page coordinates (PDF points) to the
normalized page with **rotate → perspective → crop → deskew** composition.
Reference pages
stay raw: config boxes and anchor patches remain reference-page points, and the
registration matrix maps reference pixels to normalized target pixels. The same
transform is used by registration, field-box mapping, previews and
verification.

Text pages are never flattened. Orientation and crop are applied with PDF
`/Rotate` and `/CropBox` after masking; deskew stays off for text pages because
it would require rasterization. Image-only pages use the raster path and are
replaced with the normalized image. Orientation detection uses native text
direction where available and the optional Tesseract OSD extra for image-only
pages. If a detected crop would exclude a configured field, the page is
re-registered without the crop so a blank field is never trimmed away.

## Manifest v2

```json
{
  "manifest_version": 2,
  "input": "statement.pdf",
  "input_path": "/abs/statement.pdf",
  "output": "statement.masked.pdf",
  "seed": 7,
  "page_count": 4,
  "pages": [
    {
      "page": 1,
      "page_type": "summary",
      "status": "masked",
      "recognition": {"method": "rule", "confidence": 0.98,
                       "candidates": [], "text_source": "native",
                       "ocr_engine": null},
      "preprocess": {
        "rotation_deg": 0,
        "crop_box": [66, 39, 310, 749],
        "deskew_deg": 0.0,
        "perspective_quad": null,
        "source_width": 612,
        "source_height": 792,
        "normalized_width": 244,
        "normalized_height": 710
      },
      "reference_page": 1,
      "registration": {
        "inliers": 0.94,
        "inlier_count": 412,
        "inlier_ratio": 0.94,
        "scale": 0.999,
        "angle_deg": 0.1,
        "method": "similarity",
        "warning": null
      },
      "deskew": null,
      "fields": [],
      "verify": {
        "ok": true,
        "old_removed": true,
        "changed_outside_fields": 0.0,
        "fields_checked": 0,
        "fields_failed": 0,
        "errors": [],
        "status": "ok"
      },
      "warnings": []
    }
  ],
  "fields": [],
  "pii_candidates": [],
  "registration": {"inliers": 0.94, "scale": 0.999, "angle_deg": 0.1},
  "deskew": [],
  "sanitize": {
    "metadata_removed": true,
    "xmp_removed": true,
    "attachments_removed": [],
    "annotations_removed": 0,
    "widgets_removed": 0,
    "links_preserved": 2,
    "raster_links_restored": 1
  },
  "verify": {"ok": true, "old_removed": true, "changed_outside_fields": 0.0,
             "fields_checked": 0, "fields_failed": 0, "errors": []},
  "warnings": []
}
```

`pages` is the authoritative per-page record. The top-level `fields`,
`registration`, `deskew`, `sanitize`, `pii_candidates`, `verify` and `warnings`
keys remain for
review, workbench and legacy consumers; `fields` is the flattened page field
list. Every page, including unmatched and no-field pages, gets a record and is
normalized in the output. Field rows also carry `box_source` (the raw input
page region used for before-crops), while `box_target` is the normalized output
region. Raster page replacements are deferred until all pages are prepared and
then applied in reverse page order so page indices stay stable.

`sanitize` reports output cleanup: metadata/XMP, embedded files, non-link
annotations and leftover widgets are removed, while links and page labels are
preserved. Verification fails if any of those leakage surfaces remain.

## PII candidates

The `pii` stage runs a detector over the page text with the OCR word boxes:

1. Recognize the page type (page-map/rules/sequence/single-template).
2. Register the normalized target page against its reference page.
3. Detect PII spans with regex (default) or the optional local Presidio
   analyzer.
4. Map each span to OCR word boxes, then to the three page frames.

`PiiCandidate` carries:

- `box` / `box_source` — raw input page points (review crops)
- `box_target` — normalized target page points (overlays and registration)
- `box_ref` — reference-page points (ready for a YAML field)

Native OCR boxes are converted through `PageTransform`; external OCR boxes are
already in the normalized frame. `box_ref` is produced by inverting the
registration matrix, so it is only available when the stage runs with a config.

Accepted candidates append fields with `source: auto_pii`, `pii_type`,
`confidence` and the generator mapping from `formmask-pii`. Both v1 and v2
write the detected target page as an explicit `page`, so a per-transaction
value is masked only where it was found; on v2, delete `page` to opt into
applying the field to every target page of its `page_type`. Detection counts
duplicate spans in document order, so two identical values map to two word
boxes instead of collapsing onto the first. Acceptance is explicit through
`formmask pii --accept`, `POST /api/pii/accept`, or the workbench PII tab; PII
is never auto-applied during a batch run.

With `pii.scan_on_run: true`, `run` scans each page after recognition and
writes candidates to `<out>/pii_queue.jsonl` and the manifest. The queue is
advisory: `formmask pii --queue <out>/pii_queue.jsonl --accept ...` applies
selected rows without rescanning, and `GET /api/pii/queue?out=` returns them
to the workbench/SPA.

## Feature roadmap

1. **Config v2 + transforms** — shared schemas, v1 migration, box mapping tests.
2. **Preprocessing** — ✅ done: orientation, crop, raster deskew, transform
   mapping, normalized-target registration, box_source/box_target previews.
3. **Recognition + registration** — ✅ done: page-map overrides, rules,
   bookmark/page-label routing, whole-document sequence alignment, ORB layout
   fallback, per-page registration against the matched reference page.
4. **Multi-page orchestration** — ✅ done: page-level masking, safe raster page
   replacement order, all-page verification, manifest v2, working `mask` and
   `verify` stages, per-page `doctor`/`anchors`.
5. **OCR/PII** — ✅ done: native/Tesseract/RapidOCR policy, recognition wiring,
   OCR box mapping, optional Presidio, and the accepted-candidate → field
   workflow in the CLI, API and workbench.
6. **React UI** — ✅ alpha landed in `apps/web`: document/template/fields/run/review,
   v1+v2 field editing, PII acceptance, full-page before/after viewer and
   field-crop review. Production static serving is deferred.
7. **Evaluation harness** — ✅ stage-report and run-manifest aggregation, plus
   labeled page-type and field/box accuracy via `formmask eval --labels`;
   broader labeled fixtures remain (see below).

### Page-classifier decision

Recognition intentionally stops at the deterministic cascade above. A trained
NLP page classifier would need per-form training data and a bundled model,
would drift when forms change, and still cannot separate pages that differ only
by layout (the ORB fallback already covers that case). Rules, bookmarks/page
labels, sequence alignment and layout are explainable and fully offline, and
`formmask eval --labels` now supplies the feedback needed to find gaps. Revisit
a classifier only when labeled runs show unmatched pages with enough text that
rules cannot distinguish; extend rules, sequence, bookmarks or `page_map`
first. Unmatched warnings now point at those options.

## Independent testing and efficacy review

Package-local tests live under `packages/<name>/tests/`; root `tests/` holds
integration tests. Every stage should have a small deterministic fixture and a
contract test asserting the `StageResult` shape.

Metrics to capture per stage:

- **preprocess**: rotation, crop coverage, deskew angle, confidence
- **ocr**: word/line count, engine, text length
- **recognize**: page type, confidence, method, text source, layout candidates
- **register**: inliers, inlier ratio, scale, angle, warning
- **locate**: resolved count, anchor scores, fallbacks
- **pii**: candidate count by type, confidence distribution
- **mask**: status counts, raster fallback rate
- **verify**: `ok`, `old_removed`, `changed_outside_fields`, per-field failures,
  page-count/missing-page errors

`formmask_pipeline.eval.aggregate_stage_reports` aggregates saved stage report
JSON files by stage, including numeric min/max/mean/sum summaries.
`aggregate_manifests` summarizes run output instead: document/page/field
counts, verification pass rate, field status counts, recognition methods,
page types, unmatched pages, registration inlier ratios and
`changed_outside_fields`. The `formmask eval PATH...` command scans directories
for both `*_report.json` and `manifest.jsonl`, with `--out FILE` and
`--require-ok` for CI (failed stages, document errors or failed verification).
`--labels FILE` reads page-type and field ground truth
(`{"form.pdf": {"1": "summary", "2": {"fields": ["account"], "fields_complete": false}}}`).
`score_page_types` reports page-type accuracy, per-type recall, mismatches and
missing documents; `score_fields` matches expected field names on each page,
checks optional boxes by IoU (`reference`, `input` or `target` frame) and
reports missed/unexpected fields. `--min-accuracy` and
`--min-field-accuracy` gate the two scores.
