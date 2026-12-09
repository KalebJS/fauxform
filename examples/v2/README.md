# v2 examples

`multipage.example.yaml` is the illustrative shape for a multi-page statement.
Replace its reference path and page numbers before using it. It also shows the
OCR policy keys (`ocr`, `ocr_engine`, `ocr_min_chars`), an optional sequence
entry and `page_map` overrides.

OCR adapters are optional extras: `uv pip install -e 'packages/formmask-ocr[tesseract]'`
(also needs a local `tesseract` binary) or
`uv pip install -e 'packages/formmask-ocr[rapidocr]'`. Without either,
`ocr: auto` falls back to the native text layer with a warning.

`multipage.sample.yaml` runs against the generated sample fixture. From the repo
root:

```bash
python samples/make_samples.py
formmask run --config examples/v2/multipage.sample.yaml \
  --input samples/multipage_statement.pdf --out /tmp/fm_mp --seed 7 --review
```

For the live inspector:

```bash
formmask serve --config examples/v2/multipage.sample.yaml
# open /pipeline
```

The reference PDF resolves against the process cwd, so run from the repo root.
