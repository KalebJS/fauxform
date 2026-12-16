# fauxform-pii

PII candidate detection, box mapping and the accepted-candidate → field
workflow. Candidates are reviewable suggestions; nothing is applied until a
candidate is explicitly accepted.

- `regex.py` — deterministic email/phone/SSN/account/date/address/ZIP patterns
- `forms.py` — form-label detector and the `forms` (labels + regex) detector;
  candidates keep the matched `label` for entity grouping review
- `presidio.py` — optional local Presidio detector with entity mapping
- `boxes.py` — maps a detected text span to the union of OCR word boxes
- `mapping.py` — maps a PII type to a fauxform generator
- `workflow.py` — converts accepted candidates into YAML field rows
- `base.py` — detector protocol

Detectors accept optional OCR `words` (`(text, box)` tuples or objects with
`.text`/`.box`). The PII stage supplies them so `PiiCandidate.box` is populated
in the OCR frame.

Boxes use PDF points. `box`/`box_source` are raw input points, `box_target` is
the normalized target frame and `box_ref` is reference-page points. Only
`box_ref` is field-ready; it is produced by running detection with a config so
the page can be registered to its reference page.

## Form labels

`forms` is the default detector. It combines the structured regex pass with a
label pass that groups word boxes into lines, matches known form labels and
validates the value in the row below (or to the right for inline layouts).
This is what lets it find names, street addresses, apartments, cities, states,
ZIP codes and comb-spaced SSNs, which have no reliable generic regex shape.
Use `regex` for unlabeled documents and `presidio` for unlabeled person names.

## Presidio

```bash
uv sync --all-packages --extra presidio
# uv venvs do not ship pip; spaCy's downloader shells out to it.
uv pip install pip
.venv/bin/python -m spacy download en_core_web_sm
fauxform pii --config form.yaml --input doc.pdf --page 1 \
  --detector presidio --model en_core_web_sm
```

Presidio's default analyzer expects `en_core_web_lg`; when only
`en_core_web_sm` is installed, set `pii.model: en_core_web_sm` in the config
(or pass `--model en_core_web_sm`). No model is downloaded at runtime. For an
offline install, pass a local spaCy model wheel to `uv pip install` instead of
using `spacy download`.

Presidio is a text NER detector: it needs extractable text and does not read
handwriting. Use it for unlabeled names in prose or text-layer pages; keep
`forms` for form labels and `regex` for structured identifiers. A dynamic parse
page enables it with `parse.pages[PAGE_TYPE].detectors: [forms, regex,
presidio]`; the model still comes from the top-level `pii.model`.

## Accepting candidates

```bash
fauxform pii --config form.yaml --input doc.pdf --page 1
fauxform pii --config form.yaml --input doc.pdf --page 1 --accept 1,3
```

Accepted candidates append fields with `source: auto_pii`, `pii_type`,
`confidence` and a generator from `mapping.py`. A candidate may carry an
advisory `entity_key`/`entity_role` from `fauxform-entities`; acceptance copies
the key into `generator.key` and uses an entity-aware field name. Signature
candidates can carry `field_kind: region`/`generator_type:
signature_scribble`, and street-only address candidates can request the
`street` generator. Target scans get a `page_type` plus an explicit `page`, so
the field applies only to the detected target page. Reference-page scans omit
`page` and apply to every page of the type. Delete `page` to opt into that
fan-out for a target scan. The workbench PII tab and `POST /api/pii/accept` use
the same writer. Candidates are never auto-accepted by default.
