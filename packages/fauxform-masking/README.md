# fauxform-masking

The masking engine. It chooses between two paths per page:

- **Text layer**: redact the selected characters with `fill=False`, then
  re-insert replacement text at the first glyph origin using the original
  baseline, size, colour and closest built-in font.
- **Image only**: 300 dpi ink-mask inpaint before drawing replacement text.

Region fields use rule-aware banded redaction; optional signatures are
composited over the cleared box. `mask_page` applies one page's resolved
fields, `mask_document` defers and applies raster page replacements in reverse
order, and `verify_document` checks old text removal, surviving widgets and
leaks, visible ink changes inside field boxes (including image-backed and
hybrid pages), plus pixel changes outside field boxes on every page.

Module map: `engine.py` owns the public facade (`mask_page`, `mask_document`,
`resolve_field_box`), `field_ops.py` owns per-field masking, `text_layer.py`
owns character selection/redaction and rule bands, `raster_layer.py` owns
raster patch rendering, verification lives in `verify.py`, `sanitize.py` owns
metadata/annotation cleanup and leak checks, `models.py` holds the page/job
dataclasses, and `geometry.py` holds the small box/text-frame helpers shared by
masking and verification.

`mask_document` also sanitizes the output: metadata/XMP and embedded files are
cleared, all widgets and non-link annotations are removed, and `/AcroForm` is
nulled. Link annotations survive (including on raster replacements, where they
are mapped through `PageTransform`), and page labels are preserved. The report
is returned under `MaskedDocument.sanitize` and written to the manifest.
