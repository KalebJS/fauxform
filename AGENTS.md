# AGENTS.md

Local-first PDF masker: one YAML template plus a reference page drives batch replacement of form values into masked PDFs, `manifest.jsonl`, and `review.html`. Hard constraints: no network at runtime, no CDN or downloaded fonts, no frontend build step for the current workbench.

This is a `uv` workspace. Pipeline stages are separate packages under `packages/`; the FastAPI backend lives under `apps/api`; `apps/web` is reserved for the future React SPA.

## Setup and commands

```bash
uv sync        # creates .venv, installs every workspace package plus dev tools
```

- Use the venv for everything; the system `python3` is not the project environment.
- Full suite: `.venv/bin/python -m pytest -q` (~10 s). Focus with
  `.venv/bin/python -m pytest tests/test_deskew.py -q` or `-k <pattern>`.
- Lint and import order: `.venv/bin/ruff check .` (fix with `--fix`).
- CLI, from the repo root: `.venv/bin/formmask {init,anchors,doctor,run,stage,review,serve}`
  or `.venv/bin/python -m formmask_cli ...`. `.venv/bin/python -m formmask ...`
  still works through the umbrella package.
  `doctor --config X --input FILE` prints registration quality and anchor scores without writing.
  `stage NAME --input FILE [--config X] [--page N] [--out DIR]` runs one pipeline stage and writes `<stage>_report.json`.
- Smoke run:
  ```bash
  .venv/bin/formmask run --config examples/form4471c.yaml \
    --input samples/form4471c.pdf --out /tmp/fm_out --seed 7 --review
  ```
- No formatter or typecheck gate; pytest and ruff are the automated checks.

## Code map

- `packages/formmask-core/src/formmask_core/` — config parsing (v1 + v2), PDF rendering, point/pixel geometry, cache, manifest writing, shared `schemas.py` and `stages.py` contracts.
- `packages/formmask-generators/src/formmask_generators/values.py` — deterministic values, `ValueCache`, `seed_for`, procedural signatures.
- `packages/formmask-registration/src/formmask_registration/registration.py` — ORB features, matching and RANSAC similarity (also used for layout scoring); `anchors.py` — NCC anchor search.
- `packages/formmask-preprocess/` — orientation (native text direction + optional Tesseract OSD), content crop, projection deskew, and `PageTransform` mapping/application to PDF pages and rasters.
- `packages/formmask-ocr/` — native PyMuPDF extraction plus optional Tesseract and RapidOCR adapters; `extract_text` owns the `auto|never|always` policy.
- `packages/formmask-pages/` — page templates, rules, document sequence alignment, ORB layout fallback and page-map overrides.
- `packages/formmask-pii/` — regex + optional Presidio detection, OCR word-box mapping, PII→generator mapping and accepted-candidate field writing.
- `packages/formmask-masking/src/formmask_masking/engine.py` — the two masking paths, deskew, per-field processing, page-level `mask_document`/`verify_document`, and the legacy `process_document` wrapper. Most masking work lands here.
- `packages/formmask-pipeline/src/formmask_pipeline/` — `runner.py` batch loop; `registry.py` stage harness; `document.py` multi-page orchestrator and `mask`/`verify` stage implementations; `routing.py` page-type/field selection; `review.py`; `eval.py`.
- `packages/formmask-cli/src/formmask_cli/main.py` — argparse commands and CLI-only helpers (init, anchor cropping, doctor, stage).
- `apps/api/src/formmask_api/app.py` — the entire FastAPI app and routes; `jobs.py` — background job state; `ui.py` — one inline HTML/CSS/JS string. No template or static dirs.
- `packages/formmask/src/formmask/` — umbrella package, only forwards `python -m formmask` to the CLI.
- `samples/make_samples.py` — reportlab fixture generator; `examples/form4471c.yaml` — canonical v1 config; `examples/v2/` — experimental multi-page shape.
- `docs/architecture.md` — target pipeline, stage table, manifest v2 and roadmap. `docs/NOTES.md` records measured masking/deskew rationale; some details are stale — trust code and tests. `docs/history/` is historical build record, not current process rules.

## Package boundaries

Dependencies flow one way. `formmask-core` and `formmask-generators` are
leaves; `formmask-registration`, `formmask-preprocess`, `formmask-ocr` and
`formmask-pii` depend on core; `formmask-pages` adds registration;
`formmask-masking` adds generators + registration; `formmask-pipeline` composes
masking + preprocess + ocr + pages + pii; `formmask-api` and `formmask-cli`
depend on pipeline. Never import a higher layer from a lower one. Add new
workspace packages as `packages/<name>` with a `pyproject.toml` and `src/`
layout, then run `uv lock && uv sync`.

## Non-obvious rules

- Config boxes and `anchor.search` are **PDF points, top-left origin, y down**. The registration matrix is **reference pixels → normalized target pixels at `reference.dpi`**; convert with `formmask_core.render.pt_to_px`/`px_to_pt` around `Registration.apply`. Unit errors are invisible with identity registration and scale offsets by `dpi/72` otherwise.
- `PageTransform` composition is **rotate → crop → deskew**. `rotation_deg` is an extra clockwise quarter-turn on top of PDF `/Rotate`; `crop_box` is in the oriented frame; `deskew_deg` is the corrective OpenCV angle. Reference pages stay raw; field rows carry `box_ref`, normalized `box_target`, and raw-input `box_source` for previews. Text pages are never deskewed or flattened: apply `/Rotate`/`/CropBox` after masking. Image-only orientation uses the optional `pytesseract` extra plus a local Tesseract binary.
- `anchor.search` is `[x, y, width, height]`, not `[x0, y0, x1, y1]`. Anchor patches resolve against the config file's directory, but `reference.pdf` resolves against the process cwd — run from the repo root or use absolute reference paths.
- Text-layer pages must not be flattened: redact spans with `fill=False` and re-insert at the original span origin/size/font. A `region` field may add a local patch, but never a full-page image. White fills or `text=` redaction destroy form rules.
- Image-only pages: 300 dpi ink-mask + `cv2.inpaint`; never erase with a filled rectangle. On text pages, `region` uses rule-aware banded redaction (`erase_graphics: bands|touched|none`).
- Deskew: `registration.angle_deg` is the tilt to pass directly to `_rotate_image`; negating it doubles the tilt. Pages below `DESKEW_MIN_DEG = 0.15` are untouched.
- Determinism: `seed_for(config.name, input filename, run seed)` plus a per-document cache; fields sharing `generator.key` get one value. Do not add time/global randomness.
- Registration is computed **per target page** against the reference page for its recognized page type. v1 configs use the synthesized `page_1` template; v2 configs use `reference.pages`. `verify.changed_outside_fields` is measured per page (and aggregate max at the top level).
- Raster page replacement inserts then deletes a page, so `mask_document` defers all raster replacements and applies them in **reverse page order** after every page has been prepared. Text-layer pages are edited in place. Do not replace a raster page while later page indices are still needed.
- `formmask anchors --auto` assigns missing anchors before cropping and updates the parsed YAML in place, so optional keys survive. Anchors are cropped from each field's reference page (`page_type` template or `config.reference_page`), not always page 1.
- `formmask review --out DIR` resolves before-crops from `DIR`; if inputs lived elsewhere, rerun with `run --review` or before/after crops will be identical.
- Config v2 (`reference.pages`, `recognition`, `preprocess`, `page_type` fields) is now executed by `DocumentPipeline`. v1 configs synthesize a `page_1` template; v2 fields without an explicit `page` apply to every page of their `page_type`, while an explicit `page` pins the field to that target page.
- Manifest v2: `pages` is a per-page array and `page_count` is the integer count. Top-level `fields` is the flattened page field list kept for review/workbench compatibility; `registration`, `deskew` and `verify` also have top-level compatibility views. Field rows use the actual target page in `page`, plus `page_type` and `reference_page`; boxes are `box_ref` (reference), `box_target` (normalized output) and `box_source` (raw input).
- Every stage returns `formmask_core.StageResult` with `data`, `metrics`, `warnings`, `artifacts`, `elapsed_s` and `error`. Use `formmask stage NAME` to run one stage; `mask` writes `<stem>.page<N>.masked.pdf`, `verify` reads a run's `manifest.jsonl`. Preprocess reports orientation/crop/deskew and normalized size; OCR honors `recognition.ocr`/`ocr_engine`; the `recognize` stage runs the whole-document cascade when a sequence is declared. The `pii` stage maps candidate spans to raw/normalized/reference boxes and `formmask pii --accept` writes explicit selections as `source: auto_pii` fields.
- Stage registry lives in `formmask_pipeline.registry`; keep the CLI and future API on that registry rather than reimplementing stage calls. The multi-page plan and stage table are in `docs/architecture.md`.

## Workbench

- `formmask serve` and `formmask-api` bind 127.0.0.1 only. Keep UI assets inline in `apps/api/src/formmask_api/ui.py`; tests assert no `http://`/`https://`, exact CSS/HTML snippets, and run `node --check` on the served script (skipped if node is absent). Update pinned tests with intentional UI changes.
- The FastAPI routes live in `app.py`; CORS is preconfigured for the future Vite dev server on port 5173. Per-stage API endpoints (`POST /api/stage/{stage}`) are planned to call the same `formmask_pipeline.registry` used by the CLI.

## Test traps

- Run pytest from the repo root. `tests/test_deskew.py` and two tests in `tests/test_region_redaction.py` read gitignored `tmpcheck/form_scan.pdf` and `tmpcheck/form_src.pdf`. `conftest.py` does not generate them; do not delete `tmpcheck/`, and expect those tests to fail in a fresh clone.
- `conftest.py` regenerates `samples/*.pdf` every session via `samples/make_samples.py`; `samples/*.pdf`, `out/`, and cache artifacts are ignored. Never commit generated PDFs.
