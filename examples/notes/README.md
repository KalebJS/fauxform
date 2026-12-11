# Notes packet examples

A five-page packet with a freeform notes page: summary, transactions, notes,
authorization and attachment. The base notes body is a raster image, so the
printed header and the printed date/signature stay in the text layer while the
handwritten body has no extractable text.

The config declares a `parse` policy for the `notes` page type. Phase 0 ships
the fixture and the recognition baseline; the parser and black-bar rendering
land in Phase 1. Until then `parse` is an additive block the loader preserves
but does not act on.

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
| `notes_typed.pdf` | 5 | Printed notes rasterized into the image (RapidOCR fixture) |
| `notes_text.pdf` | 5 | Printed notes in the text layer (Phase 1 text-layer bar test) |

## Run

`reference.pdf` resolves against the process cwd, so run from the repo root.

```bash
.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_base.pdf --out /tmp/fm_notes --seed 7 --review

.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_long.pdf --out /tmp/fm_notes_long --seed 7 --review

.venv/bin/formmask run --config examples/notes/notes.yaml \
  --input samples/generated/notes_fallback.pdf --out /tmp/fm_notes_fb \
  --seed 7 --allow-unrecognized
```

`notes_long` and `notes_headers` exercise sequence repeat: the `notes` entry
repeats, so the signature and attachment pages shift to 6 and 7. Static
`notes_date`/`notes_signature` fields stay pinned to page 3; the unpinned
`notes_prepared_by` field follows every continuation page.

The fallback fixture needs `--allow-unrecognized` in Phase 0. Phase 1 adds
`parse.fallback` so the extra page can be redacted instead of skipped.
