# formmask pipeline architecture

Status: **multi-page orchestration landed**. `formmask run` now executes
`DocumentPipeline`: native-text page recognition, per-page registration against
the recognized page type's reference page, page-level masking, all-page
verification and manifest v2. Preprocessing is still identity, OCR is native
PyMuPDF extraction, layout fallback is not implemented, and PII remains a
review scaffold.

## Package map

```
formmask-core          config, rendering, geometry, cache, manifest, stage contracts
formmask-generators    deterministic values and signatures
formmask-registration  ORB registration + anchor search
formmask-preprocess    orientation, content crop, deskew, page transforms
formmask-ocr           native text + optional OCR adapters
formmask-pages         page templates, rules, layout fallback, sequence mapping
formmask-pii           PII candidates + generator mapping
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
| `preprocess` | identity | records `PageTransform`; detection is scaffolded |
| `ocr` | native | PyMuPDF text/words; external OCR adapters scaffolded |
| `recognize` | rules/order | text/regex rules, sequence fallback, single-template fallback |
| `register` | working | ORB registration against the chosen reference page |
| `locate` | working | field boxes through registration and anchors |
| `pii` | regex | reviewable candidates; OCR box mapping is scaffolded |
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
```

Every stage can write `<stage>_report.json` into the output directory. The same
registry is intended to back `POST /api/stage/{stage}` in the FastAPI app.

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
  ocr: auto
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
  layout_fallback: true
  min_confidence: 0.6

preprocess:
  auto_rotate: true
  crop: content
  deskew: straighten
  perspective: false
  margin_pt: 6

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

## Document flow

```
Input PDF
  → inspect metadata/native text
  → preprocess each page (identity today; records PageTransform)
  → OCR only when native text is missing and enabled (native text today)
  → recognize page type:
       rules → sequence → single-template fallback
  → resolve the matched reference page template
  → select v2 fields by page_type (v1 fields by page number; explicit page pins)
  → register that target page to that reference page
  → resolve field boxes through registration and anchors
  → mask the page with the text-layer or raster engine
  → defer raster page replacement, then apply in reverse page order
  → verify every page (old text removed, pixels changed outside fields)
  → write output PDF, manifest v2, review assets
```

`PageTransform` maps source page coordinates to the normalized page. The same
transform must be used by previews, field boxes, masking and verification. In
the current phase it is identity, so non-identity mapping remains a preprocess
task.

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
      "recognition": {"method": "rule", "confidence": 0.98, "candidates": []},
      "preprocess": {"rotation_deg": 0, "crop_box": null, "deskew_deg": 0.0},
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
        "old_removed": true,
        "changed_outside_fields": 0.0,
        "fields_checked": 0,
        "fields_failed": 0,
        "status": "ok"
      },
      "warnings": []
    }
  ],
  "fields": [],
  "registration": {"inliers": 0.94, "scale": 0.999, "angle_deg": 0.1},
  "deskew": [],
  "verify": {"old_removed": true, "changed_outside_fields": 0.0},
  "warnings": []
}
```

`pages` is the authoritative per-page record. The top-level `fields`,
`registration`, `deskew`, `verify` and `warnings` keys remain for review,
workbench and legacy consumers; `fields` is the flattened page field list.
Every page, including unmatched and no-field pages, gets a record. Raster page
replacements are deferred until all pages are prepared and then applied in
reverse page order so page indices stay stable.

## Feature roadmap

1. **Config v2 + transforms** — shared schemas, v1 migration, box mapping tests.
2. **Preprocessing** — orientation, crop, raster deskew, transform composition.
3. **Recognition + registration** — rule/layout/sequence matching, per-page
   registration against the matched reference page.
4. **Multi-page orchestration** — ✅ done: page-level masking, safe raster page
   replacement order, all-page verification, manifest v2, working `mask` and
   `verify` stages, per-page `doctor`/`anchors`.
5. **OCR/PII** — local OCR adapters, Presidio option, PII box mapping, review
   flow that writes accepted candidates as fields.
6. **React UI** — wizard for document/recognition/preprocess/fields/test/review,
   full-page before/after viewer plus field-crop review.
7. **Evaluation harness** — labeled fixtures and per-stage metrics (see below).

## Independent testing and efficacy review

Package-local tests live under `packages/<name>/tests/`; root `tests/` holds
integration tests. Every stage should have a small deterministic fixture and a
contract test asserting the `StageResult` shape.

Metrics to capture per stage:

- **preprocess**: rotation, crop coverage, deskew angle, confidence
- **ocr**: word/line count, engine, text length
- **recognize**: page type, confidence, top-1/top-2 margin, method
- **register**: inliers, inlier ratio, scale, angle, warning
- **locate**: resolved count, anchor scores, fallbacks
- **pii**: candidate count by type, confidence distribution
- **mask**: status counts, raster fallback rate
- **verify**: `old_removed`, `changed_outside_fields`, per-field failures

`formmask_pipeline.eval.aggregate_stage_reports` currently aggregates saved
stage report JSON files. Labeled benchmarks and a `formmask eval` command are
the next step.
