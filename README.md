# formmask

A local-first Python CLI for turning a family of identical-layout document PDFs (forms, statements, letters) into a masked synthetic test set for vision models.

## Quickstart

```bash
# 1. Generate fixture PDFs
.venv/bin/python samples/make_samples.py

# 2. Crop anchor patches and run masking
.venv/bin/python -m formmask anchors --config examples/form4471c.yaml
.venv/bin/python -m formmask run   --config examples/form4471c.yaml --input samples --out /tmp/fm_out --seed 7 --review

# 3. Inspect results
open /tmp/fm_out/review.html
```

## How it works

1. **Config-driven templates** — a YAML file names the reference PDF, page, DPI, and every field box + generator.
2. **Registration** — ORB keypoints + `cv2.estimateAffinePartial2D` estimate a 4-DOF similarity (translation, uniform scale, rotation) from the reference page to each target page.
3. **Anchor search** — optional anchor patches refine field locations with normalized cross-correlation.
4. **Two masking paths**:
   - **Text-layer PDFs**: redact the original text span with `fill=False`, then insert the generated string at the original baseline with matching font/size/color. This preserves surrounding rules.
   - **Scanned / raster pages**: render at 300 dpi, build an ink mask, drop high-coverage rule rows, dilate, `cv2.inpaint`, and draw the replacement at the original baseline.
5. **Verification** — after processing, the original value is asserted absent from the output text layer, and the pixel change outside field boxes is measured.
6. **Manifest + review** — `manifest.jsonl` records every field's before/after; `review.html` shows side-by-side crops.

## CLI

```
formmask init   --pdf SAMPLE.pdf --page 1 --out form.yaml [--dpi 150]
formmask anchors --config form.yaml [--auto]
formmask run    --config form.yaml --input DIR_OR_GLOB --out OUTDIR [--seed 1] [--limit N] [--dry-run]
formmask review --out OUTDIR
formmask serve  --config form.yaml [--port 8765]
formmask doctor --config form.yaml --input FILE
```

## Development

```bash
.venv/bin/python -m pytest -q
```

## Notes

See `NOTES.md` for design judgement calls and known limitations.
