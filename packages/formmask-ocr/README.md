# formmask-ocr

OCR adapter layer. Native PyMuPDF text extraction is always available and is
the default; OCR engines are optional extras so the base install stays light.

- `NativeTextEngine` — PyMuPDF words/lines with PDF-point boxes
- `tesseract` extra — external Tesseract binary via `pytesseract`
- `rapidocr` extra — local ONNX OCR models

`extract_text` owns the `auto | never | always` policy. `auto` keeps the native
text layer when it has at least `ocr_min_chars` characters, otherwise it tries
Tesseract, then RapidOCR, then falls back to native text with a warning.
`get_engine`/`available_engines` expose the adapters. No engine downloads models
at runtime; RapidOCR ships its models in the wheel.
