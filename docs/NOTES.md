# formmask — design notes and judgement calls

## Judgement calls

1. **Anchor search window format** — the spec shows `[40, 40, 260, 24]`, which is invalid as `[x0, y0, x1, y1]` because `y1 < y0`. I interpreted it as `[x, y, width, height]` in reference points. This is documented in the example config.

2. **Anchor patch crop source** — `formmask anchors` crops the patch from the optional `anchor.search` window; if missing, it falls back to the field box. The example config therefore supplies search windows around each label so the label itself becomes the anchor patch.

3. **Region redaction on text pages** — `region` fields now use rule-aware banded redaction. Horizontal rules that cross the box are preserved, the space between them is redacted with `PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED` and `PDF_REDACT_IMAGE_PIXELS` (so a full-page scan image survives outside the bands), and a local inpainted patch is pasted over the whole box to cover any slivers and keep the page visually intact. A `region` option `erase_graphics: bands | touched | none` (default `bands`) lets callers choose the behaviour when no rules need preserving. `none` redacts text only and leaves drawing objects in the content stream; the local patch still masks the field visually. It preserves PDF structure, not visible graphics, and is not a way to remove vector data — use `bands` or `touched` for that.

   Measured on `tmpcheck/form_src.pdf` (signature box `[226, 390, 375, 450]`):

   | call | result |
   |---|---|
   | `add_redact_annot(rect, fill=False)` + `apply_redactions(graphics=REMOVE_IF_COVERED)` | signature drawing **survives**, rule survives |
   | `add_redact_annot(rect, fill=False)` + `apply_redactions(graphics=REMOVE_IF_TOUCHED)` | signature removed, **rule at y=425 also removed** |
   | `add_redact_annot(rect, fill=(1,1,1))` + `REMOVE_IF_COVERED` | signature survives, plus a filled rect is added |

   The signature rule is only ~195 pt wide (≈1.3× the box width), so the rule detector uses a relaxed `width > 1.25 × box_width` threshold.

4. **Font matching for insert_text** — I map span font names to PyMuPDF built-in Base-14 names (`Helv`, `Tibo`, `Cour`, etc.). If a font cannot be mapped, Helvetica is used as a safe default.

5. **PIL font in raster path** — the raster path tries a small list of system TTFs and falls back to PIL's default bitmap font. No network font downloads are performed.

6. **Signature / region generator** — `signature_scribble` draws a transparent PNG procedurally (sum of two sines with a loop and an underline flourish, seeded per document+field). `region` fields erase the original art, then paste that PNG into the box: `page.insert_image` on text pages, alpha composite on the raster path. Status `replaced-signature`. A `region` with `generator: {type: blank}` erases without drawing anything.

7. **Angle extraction from affine matrix** — `cv2.estimateAffinePartial2D` returns a 2×3 similarity matrix. I extract the rotation angle via `atan2(matrix[1,0], matrix[0,0])` rather than `atan2(matrix[0,1], matrix[0,0])` to match the conventional right-handed sign.

8. **Dry-run** — prints a plan and skips writing PDFs and the manifest; no registration is performed.

9. **Review page crops** — crops are embedded as base64 PNG so `review.html` is portable and self-contained.

10. **Deterministic seeding** — `seed_for` is `sha256(config.name + input file name + run seed)`. Same config + input + run seed ⇒ same generated values.

11. **Hybrid text/image pages** — a page with both extractable text and a displayed image is still edited as a text page, never flattened. This applies when the image covers ≥25 % of the page or intersects a configured field box. After redacting the OCR text spans, each field box gets a local inpainted patch so visible scan ink cannot survive an offset text layer. Verification measures the changed fraction of old ink inside those boxes.

12. **AcroForm widgets** — PyMuPDF text extraction includes widget values, but redaction annotations do not delete the widget itself. Widgets intersecting a field box are deleted explicitly (`page.delete_widget`) and their values recorded in the manifest for verification. Widgets outside configured fields are removed by output sanitization, so the masked PDF is not an interactive form; verification fails if any widget survives.

## Known limitations

- Anchor search is NCC-based and is not rotation/scale invariant; large skews may fall back to the nominal box.
- The API is backend-only: `GET /` returns a JSON hint and no page. The React app in `apps/web` is the only UI and runs as a separate Vite dev-server process; it needs no CDN assets.
- Registration is computed per target page against the reference page for its recognized page type from `reference.pages`.
- Page recognition runs a whole-document cascade: page-map override, text rules, sequence alignment (repeats anywhere, optional entries), the single-template fallback, then ORB layout similarity for unresolved pages. Image-only pages work with OCR (`tesseract`/`rapidocr` extras) or a declared sequence; layout fallback compares normalized page rasters against raw reference pages and is never used to overrule a confident rule or sequence placement.
- OCR `auto` uses the native text layer when it has at least `ocr_min_chars` characters; otherwise it tries Tesseract, then RapidOCR, then falls back to native text with a warning. OCR boxes are in the normalized page frame when preprocessing is enabled.
- PII candidates map their text spans to OCR word boxes. Native boxes are converted to the normalized frame with `PageTransform`; external OCR boxes are already normalized. `box_ref` comes from inverting the registration matrix, so accepted candidates can be written as regular reference-page fields (`source: auto_pii`); identity-fallback registrations leave `box_ref` empty. The default `forms` detector adds a label pass on top of the regexes: labels are matched on clustered lines and the value is taken from the row below (or to the right), then validated by type. Presidio stays opt-in and needs a local spaCy model; nothing is downloaded at runtime.
- Perspective correction runs on raster pages when `preprocess.perspective` is true, or when `preprocess.perspective_quad` supplies four manual corners in the oriented frame. Auto-detection is opt-in (default `false`) and targets photographed/scanned pages; it skips low-confidence quads with a warning, and text-layer pages are never warped and report a warning instead. A full-frame page needs no correction, so the detector returns an identity result at near-full coverage.
- Image-only orientation uses Tesseract OSD through the optional `tesseract` extra. Without `pytesseract` and a local `tesseract` binary those pages keep their original orientation.

## Deskew and box mapping (measured)

**Sign convention.** `cv2.getRotationMatrix2D(center, +3)` on a page makes registration report
`angle_deg = -3`. So the deskew rotation is `rotate_about_center(img, angle_deg)` — using `-angle`
doubles the tilt instead of cancelling it. Verified: a 3° input straightens to 0.0° ±0.4, and
`rotate-back` restores 3.0° ±0.6.

**Threshold.** Pages under `DESKEW_MIN_DEG = 0.15` are left alone, so an already-straight scan is
never resampled.

**Unit bug found while implementing it.** `Registration.apply()` works in *pixels* — the matrix is
estimated on keypoints from the rendered image — but `_resolve_box` was feeding it PDF points. With
an identity registration the mistake is invisible (zero offset is zero in any unit), which is why
the first round of tests and the demo form looked perfect. The moment a page actually moves, the
offset is multiplied by `dpi/72` (~2× at 150 dpi). `anchors.py` always converted correctly;
`_resolve_box` now does too.

**Box size after rotation.** In the preprocess pipeline registration sees the deskewed target,
so the similarity has no residual rotation and absolute boxes map to a tight AABB. The removed
legacy single-registration path deskewed after mapping; there, rotating a box and taking its
axis-aligned bounds inflates it (a 202×18 pt field at 3° becomes ~202×29), which fed a too-large
font size into the raster text measurement. That path kept the rotated centre but reset the box to
`reference size × scale`.

**Raster erase mask and measurement are separate.** The erase mask is the raw ink minus only
long, thin components (rules and border ticks). The previous coverage-only cleanup also removed
dense glyph rows: on the I-9 scan it erased 3.6% of the last-name box against 24.4% raw ink (and
1.4% against 25.4% for the email), leaving readable ghost text under the replacement. Erasing now
uses the components themselves and restores their pixels after inpainting, so 4471-C border ticks
and full-cell rules survive.

**Raster font size and baseline.** Measurement now runs on the exact field box, not the 4 px erase
pad: the pad includes the label above a tight value box and inflated a 10 pt email to ~16.5 pt.
Long thin components are removed for measurement, then the contiguous row band with the most ink
is selected, so a label sliver or a border tick cannot extend the glyph band. When the reference
page has a text layer, its span size and baseline win outright: the size is scaled by the
registration and the baseline is mapped into the normalized target frame. Filled blocks
(stickers/stamps) have no glyph structure, so `_FILLED_INK_COVERAGE` (0.85) keeps the
`0.62 × box height` fallback. `tests/test_raster_font_size.py` and
`tests/test_i9_scan_quality.py` cover the scan, registered/deskewed, dense-text and I-9 cases.

**Replacement text fit.** A raster value may overhang its field box by at most 15%; beyond that it
is shrunk (floor 6 pt) so a long value cannot run into the neighbouring cell. Verification
re-renders the replacement text from the recorded size/baseline and fails when old ink survives
outside it. `rotate-back` pages skip that re-render because their replacement text is tilted.

**Text pages replace characters, not spans.** A text-page field selects the characters whose
glyph centres are inside its box, redacts only those glyphs with a tight baseline-anchored rect,
and re-inserts at the first glyph origin using the majority span's size, font and colour. PyMuPDF's
`get_textbox` and clip queries are intersection-based, so a label whose descenders touch the value
box (the I-9 labels do by 0.1–0.5 pt) used to enter `old_text`; the fallback then redacted the
whole label span and painted the replacement using the `0.62 × box height` estimate, which is
about 20% too large for a 10 pt line. The character path keeps the label and the original type
scale, including values split across fonts or comb cells. A genuine fallback now receives the
original span size and baseline, and width fitting shrinks by at most 10%. Covered by
`tests/test_text_char_replacement.py`.

## Preprocessing (measured)

- **Composition order** is rotate → perspective → crop → deskew.
  `rotation_deg` is an extra clockwise quarter-turn on top of any PDF `/Rotate`;
  `perspective_quad` corners are in the oriented frame; `crop_box` is in the
  perspective-corrected frame; `deskew_deg` is the corrective OpenCV angle about
  the cropped centre, matching `registration.angle_deg`.
- **Reference pages stay raw.** Config boxes and anchor patches are authored in
  reference-page points. The registration matrix maps reference pixels to
  normalized target pixels, so cropping/rotating the target does not require
  recomputing field boxes.
- **Text pages are never flattened.** Orientation/crop are applied to the output
  PDF with `/Rotate` and `/CropBox` after masking, so spans remain editable and
  rules survive. Deskew is skipped on text pages; registration already moves
  the boxes.
- **Raster pages** are rendered, transformed, masked, and replaced at the
  normalized size. Raster replacement remains deferred and reverse-ordered.
- **Crop guard.** A detected crop is ignored when it would keep less than 5%
  of the page (usually a stray mark) or more than 99.5% (nothing to trim).
  `margin_pt` is added before clamping. After registration, if any configured
  field would fall outside the cropped page, the crop is disabled for that page
  and the fields are re-registered; the manifest carries a warning.
- **Deskew sign.** Projection-profile search returns the corrective angle; a
  page rotated `+3°` estimates about `-3°`, exactly what
  `PageTransform.deskew_deg` expects.
- **Preview mapping.** Field rows carry `box_source` (raw input) and `box_target`
  (normalized output). `review.html` and the SPA review crops use the matching
  box for each side.

## Known issues after the deskew work

- Blank fields are not detected: a field whose old value cannot be found is filled like any other.
- Registration is a similarity (4-DOF), not a homography; keystone or page curl appears as a low
  inlier ratio plus a warning.
- Repeated page types share one document value cache, so fields with the same name
  or `generator.key` receive the same replacement value on every occurrence.
  A key is an entity: keyed person/contact/address/date/signature generators
  derive from one record, while unkeyed fields stay independent. PII scans
  suggest entity keys for review but never apply them automatically.
- The SPA is the only field editor. It preserves the raw config, anchors and page-type pins on save.
- Verification now fails on output page-count drift, missing output pages, out-of-range requested pages, field boxes outside the page, surviving form widgets, and unchanged visible ink in raster/image-backed field boxes.
