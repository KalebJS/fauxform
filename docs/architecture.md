# fauxform pipeline architecture

Status: **recognition, dynamic `redact_all` and `redact_detected` landed**.
`fauxform run` executes `DocumentPipeline`:
per-page `PageTransform` (orientation, perspective, content crop, raster
deskew), a
whole-document recognition pass (page-map override → rules → bookmark/page
label → visible heading → sequence alignment → single-template fallback → ORB
layout), per-page
registration against the
recognized page type's reference page, optional dynamic parse policy (runtime
region bars, detected PII spans and fallback pages), page-level masking,
all-page verification and manifest v2. Native PyMuPDF text is the default;
Tesseract and RapidOCR are optional OCR adapters. PII candidates map to OCR word
boxes using form-label and regex detection, with optional Presidio support;
explicitly accepted candidates become config fields, while dynamic pages apply
their own detections during masking.

## Package map

```
fauxform-core          config, rendering, geometry, manifest, stage contracts
fauxform-entities      advisory PII entity grouping for review
fauxform-generators    deterministic values and signatures
fauxform-registration  ORB registration + anchor search
fauxform-preprocess    orientation, perspective, content crop, deskew, transforms
fauxform-ocr           native text + Tesseract/RapidOCR adapters + OCR policy
fauxform-pages         page templates, rules, sequence alignment, ORB layout fallback
fauxform-pii           PII candidates, form-label/regex/Presidio detectors, detector union, box mapping, field acceptance
fauxform-masking       text/raster masking engine
fauxform-pipeline      batch runner, stage registry, document orchestrator, review, eval
fauxform-api           FastAPI backend
fauxform-cli           `fauxform` command
fauxform               umbrella package
```

Dependency direction:

```
core                  (leaf)
generators            (leaf)

registration          → core
preprocess            → core
ocr                   → core
entities              → core
pii                   → core
pages                 → core + registration
masking               → core + generators + preprocess + registration
pipeline              → core + entities + masking + preprocess + ocr + pages + pii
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

The registry lives in `fauxform_pipeline.registry`:

| Stage | Status | Purpose |
|---|---|---|
| `inspect` | working | page count, sizes, labels, text preview |
| `preprocess` | working | orientation, auto/manual perspective, content crop, raster deskew, `PageTransform` |
| `ocr` | working | native text/words; Tesseract/RapidOCR when configured |
| `recognize` | working | page-map override, rules, PDF bookmarks/page labels, visible heading aliases, document sequence alignment, single-template fallback, ORB layout fallback |
| `register` | working | ORB registration against the chosen reference page |
| `locate` | working | field boxes through registration and anchors |
| `pii` | working | PII candidates with raw/normalized/reference boxes; forms (labels + regex), regex, or optional Presidio |
| `mask` | working | mask one page into a new PDF through the shared engine |
| `verify` | working | verify a run's manifest and masked output, all pages |

Run one stage directly:

```bash
fauxform stage inspect    --input doc.pdf --out out/stages/inspect
fauxform stage recognize  --config form.yaml --input doc.pdf --page 1
fauxform stage register   --config form.yaml --input doc.pdf --page 1
fauxform stage locate     --config form.yaml --input doc.pdf --page 1
fauxform stage mask       --config form.yaml --input doc.pdf --page 1 --out out/stages
fauxform stage verify     --input doc.pdf --out out/run
fauxform stage pii        --input doc.pdf --page 1
fauxform pii              --config form.yaml --input doc.pdf --page 1 --accept 1
```

Every stage can write `<stage>_report.json` into the output directory.

## Alpha React UI

`apps/web` is the React/Vite implementation of the planned wizard and the only
UI. The FastAPI process is API-only (`GET /` returns a JSON hint), so the SPA
runs as a separate dev-server process (Vite on `127.0.0.1:5173`, `/api` proxied
to the API). The end-to-end user workflow for both front ends is in
[`usage.md`](usage.md).

| Step | Alpha coverage |
|---|---|
| Document | config path switch, new-project page types, reference PDF, page sizes/thumbnails |
| Template | page types (read-only), editable OCR/rules/sequence/page-map, preprocess and PII policy |
| Fields | draw/move/resize on a page type's reference page, `page_type` plus optional target `page` pin, generator options, PII scan/accept, save |
| Run | input scan, test one/batch, poll, cancel, per-doc status |
| Review | before/after crops with filters and reviewed state; full-page before/after with field overlays and page metrics |

These additive API routes support it: `GET /api/pdfinfo?pdf=` (page geometry),
`GET /api/config?path=` (side-effect-free read of a config) and
`POST /api/projects` (create a version 2 config with page types). Saving posts
the whole raw config to `POST /api/config`, which validates it, writes it, and
activates that path. The whole-payload save replaces edited
`fields`/`recognition`/`preprocess` sections and preserves `reference.pages`,
PII settings, anchors and unknown keys.

Deferred: anchor auto-crop UI, production static serving, per-stage debug
screens, evaluation dashboard.

## Config schema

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
  labels:                # visible top-band heading aliases per page type
    summary: ["Account summary"]
    transactions: ["Transactions", "Transaction detail"]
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
  perspective: true          # opt-in auto-detect for camera/photo scans
  # perspective_quad: [80, 60, 520, 100, 560, 740, 40, 700]  # manual override
  margin_pt: 6

pii:
  detector: forms        # forms | regex | presidio
  language: en           # Presidio language
  model: en_core_web_lg  # optional spaCy model
  min_confidence: 0.5    # optional candidate threshold
  scan_on_run: true      # queue candidates during `run`
  entity_match_threshold: 0.8  # fuzzy cross-page name/org grouping

fields:
  - name: holder_name
    page_type: summary
    kind: text
    box: [218, 186, 420, 204]
    generator: {type: person_name, key: holder}
  - name: signer_title
    page_type: signature
    kind: text
    box: [230, 207, 420, 225]
    generator:
      type: template
      key: holder
      template: "{full_name}, Authorized Signer"
```

Recognition runs the deterministic cascade in the document flow below.
`recognition.labels` maps a page type to visible top-band headings; matching is
case/punctuation-insensitive and accepts a `continued`/`cont.` suffix. Heading
matching runs after rules and bookmarks/page labels but before sequence
inference, so a printed continuation header can route a repeated page. Only the
top band (the first few lines or top ~20% of the page) is inspected, so body
text cannot trigger it. Page labels require an exact match for page types
shorter than four characters; longer names allow a `continued` prefix.

The order is deliberate: authored rules are the strongest signal, bookmarks and
page labels are author-provided document metadata, a visible heading is direct
on-page evidence but can be boilerplate, and sequence placement is structural
inference. Single-template and layout are last-resort fallbacks. A heading that
conflicts with a sequence assignment wins and records a warning, so the
manifest shows both decisions.

Dynamic parsing is additive and optional. A policy is keyed by a page type
that already exists in `reference.pages`:

```yaml
parse:
  pages:
    notes:
      mode: dynamic             # the only accepted mode; absence means static
      action: redact_all        # redact_all | redact_detected
      redaction_style: bar      # bar | erase
      region: [36, 90, 576, 740]  # reference-page points
      # redact_detected only:
      ocr: always
      ocr_engine: rapidocr
      detectors: [forms, regex]
      types: [person, phone, email, ssn, account, date, address]
      min_confidence: 0.65
      min_ocr_confidence: 0.75
      min_ocr_words: 5
      low_ocr_ink_fraction: 0.01
      on_low_ocr: redact_all    # redact_all | review | fail
  fallback:
    mode: off                   # off | dynamic
    action: redact_all
    redaction_style: bar
    # region omitted -> whole normalized target page; when set, target points
```

`redaction_style: bar` is valid only on `region` and `blank` fields. Runtime
`region` fields are ephemeral (`source: runtime_parse`) and are never written
to YAML. A configured `region` is mapped through registration and the run
fails closed when registration has a warning or a static field would sit under
the bar. A whole-page region (no `region`) needs no registration mapping.
`parse.fallback.mode: dynamic` handles unrecognized pages; fallback and
escalated pages set `review_required: true` in the manifest.

`redact_detected` re-runs OCR with the policy engine (RapidOCR by default) on
the already-normalized page, then runs the detector union (`forms`, `regex`,
optional `presidio`). Each candidate inside the region, outside static field
boxes, with an allowed `types` entry and at least `min_confidence` becomes an
ephemeral `blank` field (`source: runtime_pii`) with the policy bar style.
Candidates are also queued for review with `auto_masked: true`, `parse_action`
and `page_type`. The low-OCR guard escalates when the requested engine cannot
run, the region has no words, the median word confidence is below
`min_ocr_confidence` (default 0.75), or the region has ink but fewer than
`min_ocr_words` (default 5). `on_low_ocr: redact_all` (the default) discards the
detections and draws the full region bar instead; `review` keeps the detections
and flags the page; `fail` raises. RapidOCR is printed-text OCR, not handwriting
recognition: `redact_all` is the safe path for handwriting.

`generator.key` is a document-scoped entity key. Keyed first/last/person,
email, phone, address, company, date and signature generators derive from one
record per key; unkeyed fields stay independent. Keyed dates share one canonical
value but render in each field's `format`. `template` may reference entity
attributes (`first`, `last`, `full_name`, `email`, `address`, `date`, …).
`fauxform-entities` uses labels and page blocks to propose the same keys for PII
review; it never applies them automatically.

Every config has at least one page type. A single-page form is one `page_1`
type; multi-page documents declare one type per distinct layout. Field boxes
remain in the reference-page PDF points of their `page_type`. A field without
`page` applies to every target page recognized as its type; an explicit `page`
pins it to that target page.

`preprocess.crop` defaults to `content`. Set it to `off` for layouts that must
keep their original page geometry. Orientation and raster deskew are still
applied.

`crop` and `deskew` coerce common spellings: booleans (`false` disables,
`true` selects the default), `auto`, and case-insensitive names. `defaults.crop`
and `defaults.deskew` are fallbacks for absent or null `preprocess` keys; the
`preprocess` block wins.

## Document flow

```
Input PDF
  → inspect metadata/native text
  → preprocess each page: orientation → perspective → content crop → raster deskew
  → OCR when native text is missing/short, always, or never (config)
  → recognize the whole document:
       page_map → rules → bookmark/label → heading → sequence → single-template → ORB layout
  → resolve the matched reference page template
  → select fields by page_type (explicit page pins narrow to one target page)
  → register the normalized target page to that reference page
  → resolve field boxes through registration and anchors
       (box_target = normalized; box_source = raw input page)
  → apply the page-type parse policy:
       redact_all → one runtime region field through registration
       redact_detected → re-OCR with the policy engine, union detectors,
                         filter spans, one runtime blank field per span
       low OCR → escalate to redact_all (default) or per on_low_ocr
       unrecognized + parse.fallback: dynamic → whole-page/target region field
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
  "review_required": false,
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
      "parse": null,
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
  "entities": [],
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
`registration`, `deskew`, `sanitize`, `pii_candidates`, `entities`, `verify` and
`warnings` keys remain for review and legacy consumers; `fields` is the
flattened page field list. A page with a parse policy carries a `parse` object
(`mode`, `action`, `redaction_style`, `fallback`, `escalated`,
`escalation_reason`, `detections`, `review_required`); other pages carry
`parse: null`. Field rows carry `source`, `redaction_style`, `pii_type` and
`confidence` alongside the existing status and box fields. Detected dynamic
candidates carry `auto_masked`, `parse_action` and `page_type` on both the
manifest and `pii_queue.jsonl`. The top-level `review_required` flag is true
when any page is a dynamic fallback, an escalated page or a `redact_detected`
run. `entities` is the advisory entity dictionary built
from the PII scan; candidate rows carry the same `entity_key`/`entity_role`
annotations and no entity is applied without explicit acceptance. Every page, including unmatched and no-field pages, gets a record and is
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
3. Detect PII spans. `forms` (the default) runs the structured regex pass plus
   a label pass that pairs form labels such as "Last Name", "Address" or
   "Signature of Employee" with the value below or beside them. `regex` runs
   only the structured patterns; `presidio` is the optional local analyzer.
4. Map each span to OCR word boxes, then to the three page frames.

`PiiCandidate` carries:

- `box` / `box_source` — raw input page points (review crops)
- `box_target` — normalized target page points (overlays and registration)
- `box_ref` — reference-page points (ready for a YAML field)

Native OCR boxes are converted through `PageTransform`; external OCR boxes are
already in the normalized frame. `box_ref` is produced by inverting the
registration matrix, so it is only available when the stage runs with a config.

Accepted candidates append fields with `source: auto_pii`, `pii_type`,
`confidence` and the generator mapping from `fauxform-pii`. Target-document
scans write the detected page as an explicit `page`, so a per-transaction value
is masked only where it was found; reference-page scans omit `page` to apply the
field to every target page of its `page_type`. Delete `page` to opt into that
fan-out for a target scan. Detection counts
duplicate spans in document order, so two identical values map to two word
boxes instead of collapsing onto the first. Acceptance is explicit through
`fauxform pii --accept`, `POST /api/pii/accept`, or the SPA PII tab. PII is
never auto-applied to the config during a batch run; the only masking exception
is a page whose parse policy is `redact_detected`, where the policy applies the
detected spans as ephemeral runtime fields.

With `pii.scan_on_run: true`, `run` scans each page after recognition and
writes candidates to `<out>/pii_queue.jsonl` and the manifest. The queue is
advisory: `fauxform pii --queue <out>/pii_queue.jsonl --accept ...` applies
selected rows without rescanning. API runs write each job under
`<out>/<job_id>/`, so their queue is `<out>/<job_id>/pii_queue.jsonl`;
`GET /api/pii/queue?out=<out>/<job_id>` returns it to the SPA.

`fauxform-entities` groups candidates into an advisory entity dictionary after
detection. It uses the detector's preserved label, page blocks, exact
cross-page contact/date matches and a normalized edit-distance threshold for
names and organizations (`pii.entity_match_threshold`, default `0.8`) to
propose person, organization and date entities, then annotates every grouped
candidate with `entity_key`, `entity_label`, `entity_kind`, `entity_role`,
`entity_confidence` and `entity_reasons`. The
stage result and manifest carry `entities`; the queue rows carry the same
annotations. Accepting an entity copies its key into `generator.key`, so the
keyed value generators make the resulting fields coherent. Entity grouping
never adds fields or writes a config by itself.

## Feature roadmap

1. **Config schema + transforms** — ✅ done: shared schemas, page types, page templates and box mapping tests.
2. **Preprocessing** — ✅ done: orientation, crop, raster deskew, transform
   mapping, normalized-target registration, box_source/box_target previews.
3. **Recognition + registration** — ✅ done: page-map overrides, rules,
   bookmark/page-label routing, visible heading aliases, whole-document sequence
   alignment, ORB layout fallback, per-page registration against the matched
   reference page.
4. **Multi-page orchestration** — ✅ done: page-level masking, safe raster page
   replacement order, all-page verification, manifest v2, working `mask` and
   `verify` stages, per-page `doctor`/`anchors`.
5. **OCR/PII** — ✅ done: native/Tesseract/RapidOCR policy, recognition wiring,
   OCR box mapping, form-label/regex detection with optional Presidio, and the
   accepted-candidate → field workflow in the CLI, API and SPA.
6. **React UI** — ✅ alpha landed in `apps/web`: document/template/fields/run/review,
   page-type field editing, PII acceptance, full-page before/after viewer and
   field-crop review. The inline workbench was removed; the API is backend-only
   and the SPA runs on Vite. Production static serving is deferred.
7. **Evaluation harness** — ✅ stage-report and run-manifest aggregation.
   Labeled page-type and field/box scoring is deferred until real labeled
   fixtures exist.

### Page-classifier decision

Recognition intentionally stops at the deterministic cascade above. A trained
NLP page classifier would need per-form training data and a bundled model,
would drift when forms change, and still cannot separate pages that differ only
by layout (the ORB fallback already covers that case). Rules, bookmarks/page
labels, visible headings, sequence alignment and layout are explainable and
fully offline.
`fauxform eval` reports run health, but labeled page-type feedback is deferred
until real fixtures exist. Revisit a classifier only when labeled runs show
unmatched pages with enough text that rules cannot distinguish; extend rules,
sequence, headings, bookmarks or `page_map` first. Unmatched pages fail
verification when the config has fields unless the caller passes
`--allow-unrecognized`; add rules, a sequence, headings, bookmarks or `page_map`
instead of accepting them blindly.
Unpinned fields whose page type is absent from the document are warning-only by
default; `--require-page-types` turns that into a verification failure.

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

`fauxform_pipeline.eval.aggregate_stage_reports` aggregates saved stage report
JSON files by stage, including numeric min/max/mean/sum summaries.
`aggregate_manifests` summarizes run output instead: document/page/field
counts, verification pass rate, field status counts, recognition methods,
page types, unmatched pages, registration inlier ratios and
`changed_outside_fields`. The `fauxform eval PATH...` command scans directories
for both `*_report.json` and `manifest.jsonl`, with `--out FILE` and
`--require-ok` for CI (failed stages, document errors or failed verification).
Labeled page-type and field/box scoring is intentionally deferred until real
labeled fixtures exist; keep the aggregation path narrow until then.
