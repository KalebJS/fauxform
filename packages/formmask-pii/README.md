# formmask-pii

PII candidate detection, box mapping and the accepted-candidate → field
workflow. Candidates are reviewable suggestions; nothing is applied until a
candidate is explicitly accepted.

- `regex.py` — deterministic email/phone/SSN/account/date patterns
- `presidio.py` — optional local Presidio detector with entity mapping
- `boxes.py` — maps a detected text span to the union of OCR word boxes
- `mapping.py` — maps a PII type to a formmask generator
- `workflow.py` — converts accepted candidates into YAML field rows
- `base.py` — detector protocol

Detectors accept optional OCR `words` (`(text, box)` tuples or objects with
`.text`/`.box`). The PII stage supplies them so `PiiCandidate.box` is populated
in the OCR frame.

Boxes use PDF points. `box`/`box_source` are raw input points, `box_target` is
the normalized target frame and `box_ref` is reference-page points. Only
`box_ref` is field-ready; it is produced by running detection with a config so
the page can be registered to its reference page.

## Presidio

```bash
uv pip install -e 'packages/formmask-pii[presidio]'
# Presidio's default analyzer expects a local spaCy model, e.g.
python -m spacy download en_core_web_lg
formmask pii --config form.yaml --input doc.pdf --detector presidio
```

No model is downloaded at runtime. `PresidioDetector(model="en_core_web_sm")`
selects a smaller local model instead.

## Accepting candidates

```bash
formmask pii --config form.yaml --input doc.pdf --page 1
formmask pii --config form.yaml --input doc.pdf --page 1 --accept 1,3
```

Accepted candidates append fields with `source: auto_pii`, `pii_type`,
`confidence` and a generator from `mapping.py`. Target scans get a `page_type`
plus an explicit `page`, so the field applies only to the detected target page.
Reference-page scans omit `page` and apply to every page of the type. Delete
`page` to opt into that fan-out for a target scan. The workbench PII tab and
`POST /api/pii/accept` use the same writer. Candidates are never auto-accepted
by default.
