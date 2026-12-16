# REVIEW 3 — region erase still fails, annotator still too small

Verified against the corrected config (`tmpcheck/kaleb_acct.yaml`, signature box `[226, 390, 375, 450]`).

## 1. `region` fields do not erase vector art on a text page (critical)

Measured directly on `tmpcheck/form_src.pdf`, whose signature is one drawing group with bbox `[230, 395, 360, 445]` and a signature rule at `y = 425`:

| call | result |
|---|---|
| `add_redact_annot(rect, fill=False)` + `apply_redactions(graphics=REMOVE_IF_COVERED)` | signature drawing **survives**, rule survives |
| `add_redact_annot(rect, fill=False)` + `apply_redactions(graphics=REMOVE_IF_TOUCHED)` | signature removed, **rule at y=425 also removed** |
| `add_redact_annot(rect, fill=(1,1,1))` + `REMOVE_IF_COVERED` | signature survives, plus a filled rect is added |

So `REMOVE_IF_COVERED` does not do what its name suggests for multi-item paths, and `REMOVE_IF_TOUCHED` takes the rules with it. The signature therefore stays visible in `review.html`'s After crop.

Implement **rule-aware banded redaction** for `region` on a text page:

1. Find horizontal rules that cross the box: either vector paths in `page.get_drawings()` with `rect.height < 2` and `rect.width > 1.5 * box_width`, or (for image pages) raster rows whose ink coverage inside the box exceeds 55 %.
2. Split the box into horizontal bands between those rules (inset each band by 1.5 pt from the rule so the band does not touch it).
3. `add_redact_annot(band, fill=False)` for each band; one `apply_redactions(graphics=PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED, images=PDF_REDACT_IMAGE_REMOVE)`.
4. Then paste the local inpainted patch (`_raster_box_patch` over the whole box) so any 1–2 px sliver at the band edges is covered and the paper texture matches. This patch also guarantees the visual result even if some path object survived.
5. Add a `region` option `erase_graphics: bands | touched | none` (default `bands`) for the case where the field genuinely has no rules to preserve.

Tests:
- signature drawing gone from `get_drawings()`;
- a drawing at `y = 425` with width ≥ 190 still present;
- output page still has a text layer (`len(page.get_text()) > 100`) and no full-page image;
- After crop of the signature is blank in the review page (assert the crop's ink fraction < 2 %).

## 2. Annotator renders the page far too small

Measured in a 780 px viewport: the image pane is ~440 px wide but the `<img>` renders at **245 × 317 px** — about 19 % of its natural 1275 × 1650. Drawing a 20 pt box on that is guesswork.

- Controls column fixed at 280 px; image pane `flex: 1; min-width: 0`.
- Image: `width: 100%; height: auto; max-height: none;` inside a scrollable pane, so it renders at the pane's full width (≈ 440 px here, more on a real screen). No `object-fit: contain` on an inline image — it was the constraint fighting the natural size.
- Keep the coordinate conversion and the live `Box (pt):` readout.
- Test: assert the generated HTML has no fixed pixel width on the image element and that the controls column is `280px`.

## 3. Review table polish (small)

- `account_number` header wraps; set `th:nth-child(3) { width: 140px }` and the crops to `width: 33%` each.
- Show the generator type next to the field name (`holder_name · person_name`) — useful when scanning a batch.

## 4. NOTES.md

Remove the stale "mixed text/raster pages rebuild the whole page" limitation (fixed) and add the measured line-art finding above, with the table.

## Verification to paste

- `get_drawings()` list for `form_src.masked.pdf` (signature gone, six field rules + signature rule present).
- Ink fraction of the signature After crop (< 2 %).
- `len(page.get_text())`, `len(page.get_images())`.
- Annotator `<img>` computed width in the 780 px viewport (expect ≈ 440 px, not 245).
- `pytest -q`.

Same rules: local commits only, never push, nothing outside `~/git/fauxform`, kill any server you start.
