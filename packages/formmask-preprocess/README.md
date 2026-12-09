# formmask-preprocess

Page normalization and shared transform mapping:

- `orientation.py` — clockwise quarter-turn detection from native text
  direction, with optional Tesseract OSD for image-only pages.
- `crop.py` — content bounds for text pages (text + drawings) and raster pages
  (ink bounding box), with `margin_pt` and full-page/tiny-crop guards.
- `deskew.py` — projection-profile residual skew search. Returns the corrective
  OpenCV angle, matching `registration.angle_deg`.
- `perspective.py` — opt-in detection of the largest plausible page quad on
  raster pages (camera/photo scans), warped onto the oriented page rectangle;
  manual quads bypass detection.
- `transform.py` — composes rotate → perspective → crop → deskew into
  `PageTransform`, applies it to PDF pages (`/Rotate` + `/CropBox`, text-safe)
  or rendered rasters, and exposes `box_source`/`box_target` mapping helpers.

Image-only orientation needs the optional `tesseract` extra (`pytesseract` +
`pillow`) plus a local Tesseract binary on `PATH`:

```bash
uv pip install pytesseract
# tesseract must be on PATH
```

Text-layer pages are never perspective-warped or deskewed: both would require
flattening the page. Their boxes follow registration instead; perspective
requests on text pages are reported as warnings.
