# formmask — design notes and judgement calls

## Judgement calls

1. **Anchor search window format** — the spec shows `[40, 40, 260, 24]`, which is invalid as `[x0, y0, x1, y1]` because `y1 < y0`. I interpreted it as `[x, y, width, height]` in reference points. This is documented in the example config.

2. **Anchor patch crop source** — `formmask anchors` crops the patch from the optional `anchor.search` window; if missing, it falls back to the field box. The example config therefore supplies search windows around each label so the label itself becomes the anchor patch.

3. **Region redaction on text pages** — `region` fields now use rule-aware banded redaction. Horizontal rules that cross the box are preserved, the space between them is redacted with `PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED`, and a local inpainted patch is pasted over the whole box to cover any slivers and keep the page visually intact. A `region` option `erase_graphics: bands | touched | none` (default `bands`) lets callers choose the behaviour when no rules need preserving.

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

8. **Dry-run** — prints a plan and skips writing PDFs and the manifest, but still performs registration so the plan is informed.

9. **Review page crops** — crops are embedded as base64 PNG so `review.html` is portable and self-contained.

10. **Deterministic seeding** — `seed_for` is `sha256(config.name + input file name + run seed)`. Same config + input + run seed ⇒ same generated values.

## Known limitations

- Anchor search is NCC-based and is not rotation/scale invariant; large skews may fall back to the nominal box.
- The annotator server uses a hand-written FastAPI + vanilla JS UI with no build step or CDN assets.
- Only page 1 is processed in the current CLI batch run; multi-page documents process each page if fields are configured per page, but the example only targets page 1.
