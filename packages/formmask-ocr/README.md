# formmask-ocr

OCR adapter layer. Native PyMuPDF text extraction is always available and is
the default; OCR engines are optional extras so the base install stays light.

- `NativeTextEngine` — PyMuPDF words/lines with PDF-point boxes
- `tesseract` extra — external Tesseract binary via `pytesseract`
- `rapidocr` extra — local ONNX OCR models

> **Dependency note:** `rapidocr-onnxruntime` pulls `opencv-python` (the GUI
> wheel) while the base packages use `opencv-python-headless`. Both provide a
> `cv2` module, so installing them into one environment is unsupported and the
> import may resolve to either build. Keep the `rapidocr` extra in a dedicated
> environment, or vendor a headless-compatible RapidOCR build, if the
> duplicate OpenCV install matters.

`extract_text` owns the `auto | never | always` policy. `auto` keeps the native
text layer when it has at least `ocr_min_chars` characters, otherwise it tries
Tesseract, then RapidOCR, then falls back to native text with a warning.
`get_engine`/`available_engines` expose the adapters. No engine downloads models
at runtime; RapidOCR ships its models in the wheel.

Word and line boxes are PDF points. Native boxes are in the raw page frame;
external engines run on the normalized target raster and return normalized
frame boxes. `formmask-pii.boxes.text_span_box` turns detector spans into the
union of these word boxes.
