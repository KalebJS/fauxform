# AGENTS.md

Local-first PDF masker: one YAML template plus a reference page drives batch replacement of form values into masked PDFs, `manifest.jsonl`, and `review.html`. Hard constraints: no network at runtime, no CDN or downloaded fonts, no frontend build step.

## Setup and commands

Commands assume a repo-local Python 3.12 venv. If `.venv` is missing:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python pymupdf numpy opencv-python-headless \
  pillow pyyaml fastapi uvicorn jinja2 reportlab pytest httpx
```

- Use the venv for everything; the system `python3` is not the project environment.
- Full suite: `.venv/bin/python -m pytest -q` (~10 s). Focus with
  `.venv/bin/python -m pytest tests/test_deskew.py -q` or `-k <pattern>`.
- CLI, from the repo root: `.venv/bin/python -m formmask {init,anchors,doctor,run,review,serve}`.
  `doctor --config X --input FILE` prints registration quality and anchor scores without writing.
- Smoke run:
  ```bash
  .venv/bin/python -m formmask run --config examples/form4471c.yaml \
    --input samples/form4471c.pdf --out /tmp/fm_out --seed 7 --review
  ```
- No linter, formatter, typecheck, or CI config exists; pytest is the only automated gate.

## Code map

- `formmask/masking.py` — the two masking paths, deskew, per-field processing, output verification. Most work lands here.
- `formmask/registration.py` — ORB + RANSAC similarity; `formmask/anchors.py` — NCC anchor search.
- `formmask/runner.py` — batch loop shared by CLI and workbench; `formmask/cli.py` — argparse commands.
- `formmask/server.py` — the entire workbench (FastAPI plus one inline HTML/CSS/JS string); no template or static dirs.
- `samples/make_samples.py` — reportlab fixture generator; `examples/form4471c.yaml` — canonical config.
- `SPEC.md` and `docs/reviews/` are historical build records, not current process rules (ignore SPEC's `~/git/formmask` path rule). `NOTES.md` records measured masking/deskew rationale; read it before changing those paths, but some details are stale — trust code and tests.

## Non-obvious rules

- Config boxes and `anchor.search` are **PDF points, top-left origin, y down**. The registration matrix is **pixels at `reference.dpi`**; convert with `render.pt_to_px`/`px_to_pt` around `Registration.apply`. Unit errors are invisible with identity registration and scale offsets by `dpi/72` otherwise.
- `anchor.search` is `[x, y, width, height]`, not `[x0, y0, x1, y1]`. Anchor patches resolve against the config file's directory, but `reference.pdf` resolves against the process cwd — run from the repo root or use absolute reference paths.
- Text-layer pages must not be flattened: redact spans with `fill=False` and re-insert at the original span origin/size/font. A `region` field may add a local patch, but never a full-page image. White fills or `text=` redaction destroy form rules.
- Image-only pages: 300 dpi ink-mask + `cv2.inpaint`; never erase with a filled rectangle. On text pages, `region` uses rule-aware banded redaction (`erase_graphics: bands|touched|none`).
- Deskew: `registration.angle_deg` is the tilt to pass directly to `_rotate_image`; negating it doubles the tilt. Pages below `DESKEW_MIN_DEG = 0.15` are untouched.
- Determinism: `seed_for(config.name, input filename, run seed)` plus a per-document cache; fields sharing `generator.key` get one value. Do not add time/global randomness.
- Registration is computed only for target **page 1** and reused for all pages; `verify.changed_outside_fields` also measures only page 1.
- `formmask anchors --auto` currently crashes for fields without anchors (`TypeError: NoneType takes no arguments`) and rewrites YAML from parsed fields, dropping optional keys. Use `serve` or edit YAML instead.
- `formmask review --out DIR` resolves before-crops from `DIR`; if inputs lived elsewhere, rerun with `run --review` or before/after crops will be identical.

## Workbench

- `formmask serve` binds 127.0.0.1 only. Keep UI assets inline in `server.py`; tests assert no `http://`/`https://`, exact CSS/HTML snippets, and run `node --check` on the served script (skipped if node is absent). Update pinned tests with intentional UI changes.

## Test traps

- Run pytest from the repo root. `tests/test_deskew.py` and two tests in `tests/test_region_redaction.py` read gitignored `tmpcheck/form_scan.pdf` and `tmpcheck/form_src.pdf`. `conftest.py` does not generate them; do not delete `tmpcheck/`, and expect those tests to fail in a fresh clone.
- `conftest.py` regenerates `samples/*.pdf` every session via `samples/make_samples.py`; `samples/*.pdf`, `out/`, and cache artifacts are ignored. Never commit generated PDFs.
