# formmask-pii

PII candidate detection scaffolding. Candidates are reviewable suggestions, not
automatically applied fields.

- `regex.py` — deterministic email/phone/SSN/account/date patterns
- `presidio.py` — optional local Presidio/spaCy detector
- `mapping.py` — maps a PII type to a formmask generator
- `base.py` — detector protocol

OCR/text boxes are not yet mapped back to word coordinates in this scaffold;
the detector returns the text and an empty box until the OCR box mapper lands.
The review UI must not auto-accept candidates by default.
