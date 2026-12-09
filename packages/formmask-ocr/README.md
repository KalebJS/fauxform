# formmask-ocr

OCR adapter layer. Native PyMuPDF text extraction is always available and is
the default; OCR engines are optional extras so the base install stays light.

- `NativeTextEngine` — PyMuPDF words/lines with PDF-point boxes
- `tesseract` extra — external Tesseract binary via `pytesseract`
- `rapidocr` extra — local ONNX OCR models

No engine downloads models at runtime. The pipeline should use the native text
layer whenever it exists and only fall back to OCR when configured.
