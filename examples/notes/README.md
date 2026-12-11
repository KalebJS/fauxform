# Notes packet examples

A five-page packet with a freeform notes page: summary, transactions, notes,
authorization and attachment. The base notes body is a raster image, so the
printed header and the printed date/signature stay in the text layer while the
handwritten body has no extractable text.

The `notes` page type has a `parse` policy with `redact_all`: each notes page
gets one runtime redaction region and a visible black bar. Static date/signature
fields stay pinned to the first notes page and are outside the region.

## Generate the fixtures

From the repo root:

```bash
.venv/bin/python samples/make_samples.py
# or regenerate only the notes fixtures:
.venv/bin/python samples/notes.py
```

The generated PDFs are gitignored. `--write-configs` rewrites `notes.yaml` from
the base fixture; do not hand-edit the measured boxes:

```bash
.venv/bin/python samples/notes.py --write-configs
```

| Fixture | Pages | Coverage |
| --- | --- | --- |
| `notes_base.pdf` | 5 | Handwritten notes page, no overflow |
| `notes_long.pdf` | 7 | Two extra handwritten notes pages (`Notes` headers) |
| `notes_headers.pdf` | 7 | First notes page `Additional information`, continuations `Notes (continued)` |
| `notes_fallback.pdf` | 6 | Base packet plus one unrecognized page |
| `notes_typed.pdf` | 5 | Printed notes rasterized into the image (RapidOCR/detection fixture) |
| `notes_text.pdf` | 5 | Printed notes in the text layer (text-layer bar test) |

The shipped config uses `redact_all`. To exercise detection, switch the notes
policy to `action: redact_detected` (the example already sets
`ocr_engine: rapidocr`, `ocr: always` and `min_ocr_confidence: 0.75`):

- `notes_typed.pdf` yields `runtime_pii` bars for the printed email and SSN.
- `notes_base.pdf` escalates to `redact_all` because the OCR confidence of the
  handwriting-style squiggles is below the threshold; the page record carries
  `escalated: true`, an `escalation_reason`, and one `notes_redaction_p3` bar.

## Run

`reference.pdf` resolves against the process cwd, so run from the repo root.

```bash
.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_base.pdf --out /tmp/fm_notes --seed 7 --review

.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_long.pdf --out /tmp/fm_notes_long --seed 7 --review
```

`notes_long` and `notes_headers` exercise sequence repeat: the `notes` entry
repeats, so the signature and attachment pages shift to 6 and 7. Static
`notes_date`/`notes_signature` fields stay pinned to page 3; the unpinned
`notes_prepared_by` field follows every continuation page. Every notes page
gets `notes_redaction_p<N>` with `source: runtime_parse` and
`redaction_style: bar`; the page record carries a `parse` object. The example
also declares `recognition.labels`, so the `Additional information` and
`Notes (continued)` headers route those pages before sequence inference even
without the text rules.

The fallback fixture needs `parse.fallback.mode: dynamic` to redact its extra
page. With the shipped config (`fallback.mode: off`), pass
`--allow-unrecognized` to leave that page untouched:

```bash
.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_fallback.pdf --out /tmp/fm_notes_fb \
  --seed 7 --allow-unrecognized
```
