# formmask — design notes and judgement calls

## Judgement calls

1. **Anchor search window format** — the spec shows `[40, 40, 260, 24]`, which is invalid as `[x0, y0, x1, y1]` because `y1 < y0`. I interpreted it as `[x, y, width, height]` in reference points. This is documented in the example config.

2. **Anchor patch crop source** — `formmask anchors` crops the patch from the optional `anchor.search` window; if missing, it falls back to the field box. The example config therefore supplies search windows around each label so the label itself becomes the anchor patch.

3. **Mixed text/raster pages** — when a page contains a `region` or `overlay_image` field, the current implementation rebuilds the entire page as a raster image. This is simpler than the spec's ideal "paste back a local patch" approach. The consequence is that text fields on the same page lose their text layer when a region field is present. The dedicated `test_text_path_roundtrip` uses a region-free config to verify the text-layer path.

4. **Font matching for insert_text** — I map span font names to PyMuPDF built-in Base-14 names (`Helv`, `Tibo`, `Cour`, etc.). If a font cannot be mapped, Helvetica is used as a safe default.

5. **PIL font in raster path** — the raster path tries a small list of system TTFs and falls back to PIL's default bitmap font. No network font downloads are performed.

6. **Signature / region generator** — `signature_scribble` produces a simple procedurally drawn transparent PNG in memory. The `region` kind erases the box and does not paste the signature image back, keeping the output clean.

7. **Angle extraction from affine matrix** — `cv2.estimateAffinePartial2D` returns a 2×3 similarity matrix. I extract the rotation angle via `atan2(matrix[1,0], matrix[0,0])` rather than `atan2(matrix[0,1], matrix[0,0])` to match the conventional right-handed sign.

8. **Dry-run** — prints a plan and skips writing PDFs and the manifest, but still performs registration so the plan is informed.

9. **Review page crops** — crops are embedded as base64 PNG so `review.html` is portable and self-contained.

10. **Deterministic seeding** — `seed_for` is `sha256(config.name + input file name + run seed)`. Same config + input + run seed ⇒ same generated values.

## Known limitations

- Anchor search is NCC-based and is not rotation/scale invariant; large skews may fall back to the nominal box.
- The annotator server uses a hand-written FastAPI + vanilla JS UI with no build step or CDN assets.
- Only page 1 is processed in the current CLI batch run; multi-page documents process each page if fields are configured per page, but the example only targets page 1.
