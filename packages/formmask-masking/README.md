# formmask-masking

The masking engine. It chooses between two paths per page:

- **Text layer**: redact spans with `fill=False`, then re-insert replacement
  text at the original baseline, size, colour and closest built-in font.
- **Image only**: 300 dpi ink-mask inpaint before drawing replacement text.

Region fields use rule-aware banded redaction; optional signatures are
composited over the cleared box. `mask_page` applies one page's resolved
fields, `mask_document` defers and applies raster page replacements in reverse
order, and `verify_document` checks old text removal plus pixel changes outside
field boxes on every page. `process_document` remains a compatibility wrapper
for the original single-registration path.
