# fauxform-ocr

OCR adapter layer. Native PyMuPDF text extraction is always available and is
the default; OCR engines are optional extras so the base install stays light.

- `NativeTextEngine` — PyMuPDF words/lines with PDF-point boxes
- `tesseract` extra — external Tesseract binary via `pytesseract`
- `rapidocr` extra — local ONNX OCR models

> **OpenCV note:** `rapidocr-onnxruntime` declares `opencv-python` (the GUI
> wheel) while the base packages use `opencv-python-headless`. Installing both
> puts two `cv2` packages in one environment and may resolve to either build.
> The workspace root `pyproject.toml` adds a scoped `tool.uv` override and
> exclusion so RapidOCR resolves against `opencv-python-headless` instead.
>
> Verified command (installs every workspace package and the dev group too):
>
> ```bash
> uv sync --all-packages --extra rapidocr
> ```
>
> Result on 2026-12-10: RapidOCR 1.4.4, onnxruntime 1.32.0, headless OpenCV
> 5.1.0, one `cv2` directory. `get_engine("rapidocr")` reads a rendered page,
> `available_engines()` includes `rapidocr`, and the W-9/I-9 raster masking
> smoke runs plus the full pytest suite pass.
>
> For an already-synced venv, the equivalent pip-interface install is:
>
> ```bash
> uv pip install --no-deps 'rapidocr-onnxruntime>=1.3'
> uv pip install pyclipper shapely six tqdm
> ```
>
> `onnxruntime`, `numpy`, `Pillow` and `PyYAML` are already workspace
> dependencies. Never install the GUI `opencv-python` wheel beside the headless
> one. `uv pip check` still reports a false-positive missing `opencv-python`
> because RapidOCR's metadata names the GUI wheel; imports and masking are
> unaffected. A plain `uv sync` removes the extra again, which is expected.
>
> Tests that need real RapidOCR skip when `rapidocr_onnxruntime` is absent.
> Unit tests use the fake-engine pattern in `tests/test_engines.py`.

`extract_text` owns the `auto | never | always` policy. `auto` keeps the native
text layer when it has at least `ocr_min_chars` characters, otherwise it tries
Tesseract, then RapidOCR, then falls back to native text with a warning.
`get_engine`/`available_engines` expose the adapters. No engine downloads models
at runtime; RapidOCR ships its models in the wheel.

`get_engine("rapidocr")` returns a process-wide cached `RapidOcrEngine`
(`lru_cache(maxsize=1)`), because constructing it loads the ONNX sessions. A
run with several dynamic pages reuses one instance. Tests that substitute a fake
engine call `fauxform_ocr.clear_engine_cache()` afterwards.

Dynamic parse pages opt into RapidOCR with `parse.pages[].ocr: always` and
`ocr_engine: rapidocr`; the global recognition engine is unchanged. Re-observation
reuses the page's existing `PreprocessResult`, so only text extraction runs
again.

Word and line boxes are PDF points. Native boxes are in the raw page frame;
external engines run on the normalized target raster and return normalized
frame boxes. `fauxform-pii.boxes.text_span_box` turns detector spans into the
union of these word boxes.
