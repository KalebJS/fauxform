# REVIEW 2 — fidelity and UI

The four defects from REVIEW1 are fixed and verified (text page keeps its text layer: 309 chars, 0 images, 6 drawings; ink-height ratios 1.03–1.11). Five smaller problems remain. Fix these, add the tests, re-run, paste evidence.

## 1. Raster baseline sits on the rule instead of above it

On the scan path the replacement is drawn with its baseline at `box[3]` — the bottom of the field box, which is where the rule is. In the output the new value's baseline touches the rule while every untouched row sits ~8 px above it. Measure, don't assume:

- Take the ink mask of the **erased original** inside the box (before inpainting), and use `ink_bottom = max row containing ink` as the baseline y.
- If the box was empty (no ink), fall back to `box[3] - 0.18 * box_height`.
- Test: `|baseline_new - baseline_original| <= 2 px` at 300 dpi, for a fixture with a known original baseline.

## 2. Region redaction deletes form lines that merely cross the field

`PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED` removed the signature rule under a signature field because the rule passes through the box. Use `PDF_REDACT_LINE_ART_REMOVE_IF_COVERED` instead: strokes fully inside the box (handwriting built from curves) go, a long rule extending past both edges stays.

- Test: text page, `region` field over a signature sitting on a drawn rule; assert the rule's vector path still exists (`page.get_drawings()`) and the signature strokes are gone.

## 3. Review page is not usable for spot-checking

Current output overflows horizontally and each row is ~600 px tall, so one row fills the viewport and the After crop is off-screen. Make it a review surface:

- Thumbnails only: `.crop { max-height: 110px; max-width: 100%; width: auto; }`, no upscaling.
- Table fits the viewport: no horizontal scrollbar at 1200 px wide; use `table-layout: fixed` with sensible column widths.
- Sticky header (`thead th { position: sticky; top: 0; background: #fff; }`).
- Manifest JSON collapsed into `<details><summary>manifest</summary><pre>…</pre></details>`.
- `anchor_score` renders as `—` when null, not `1.0` / `None`.
- A "hide ticked" toggle and a running "n / N reviewed" counter (pure JS, no server).
- Test: assert the generated HTML contains `max-height` on `.crop`, a `<details`, and that no `<img` is wider than its container by construction.

## 4. Annotator does not fit the page to the pane

The rendered page at 150 dpi overflows both axes, so you must scroll while dragging — unusable for its one job.

- CSS: fit the image to the pane (`max-width: 100%; max-height: calc(100vh - 120px); object-fit: contain`), canvas absolutely positioned over the image at the *displayed* size.
- **Critical:** the box coordinates you emit must be in PDF points. With the page displayed scaled, multiply by `naturalWidth / displayedWidth` before converting px → pt (`pt = px_displayed * (naturalWidth / displayedWidth) * 72 / dpi`). A CSS-scaled image that reports displayed-space coordinates silently produces configs that are wrong by the zoom factor.
- Add a live readout of the current box in PDF points under the canvas so the user can sanity-check.
- Test: hit `/api/page` and `/api/config` with FastAPI's TestClient — page returns PNG, config POST writes YAML whose boxes round-trip through the loader.

## 5. Default separator for `digits`

When the old text is unavailable (scan / blank), `groups: [4, 4, 4]` produced `2312 2924 8238`. Default `separator` to `"-"` unless configured otherwise, so the no-context case matches the common account/phone/card shapes.

## Verification to paste

- Both inputs from `tmpcheck/`, fresh output dirs, seed 3.
- For the scan: original vs replacement ink-bottom y (px) for all three text fields.
- `page.get_drawings()` count and the signature-rule path present on the text output.
- `pytest -q` summary.
- A screenshot path or the first 40 lines of `review.html` proving the table fits.
- `curl -s -X POST localhost:8765/api/config -d '{"pdf":"tmpcheck/form_src.pdf","page":1,"dpi":150,"fields":[{"name":"x","page":1,"kind":"text","generator":"digits","box":[220,186,420,204]}]}' -H 'content-type: application/json'` and the YAML it wrote.

## Rules

Same as before: local commits only, never push, nothing outside `~/git/fauxform`, `fix:`/`feat:` commits with tests.
