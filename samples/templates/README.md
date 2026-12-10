# Vendored form templates

These are unmodified, blank U.S. government forms used to build the realistic
fixtures in `samples/real_forms.py`. They are committed so tests and local
runs never need the network.

| File | Source | Revision | SHA-256 |
| --- | --- | --- | --- |
| `irs_fw9.pdf` | <https://www.irs.gov/pub/irs-pdf/fw9.pdf> | Form W-9, Rev. March 2024 | `2d420cbb4123dcf1fb82595b2359cfbb5d81f00b9df9d359fcc7af361d093f53` |
| `irs_fw4.pdf` | <https://www.irs.gov/pub/irs-pdf/fw4.pdf> | Form W-4, 2026 | `92444d8856ce55d9e25dca8b6d1420634fc68b11e1ab1f760916ea29ddd312b2` |
| `uscis_i9.pdf` | <https://www.uscis.gov/sites/default/files/document/forms/i-9.pdf> | Form I-9, 2024 edition | `780f348c34df694bb0b4dbbfaf9f22b99b9757b80d16a37ba89aadf069597281` |

## License

These are works of the U.S. federal government. In the United States they are
in the public domain under 17 U.S.C. § 105. They are redistributed unmodified;
the filled derivatives contain only fictional data. This note is not legal
advice.

## Refreshing

```bash
python samples/fetch_templates.py
```

The fetcher verifies the pinned SHA-256 before replacing a file. If a source
publishes a new revision, update the URL/hash here and in
`samples/fetch_templates.py`, then regenerate the samples and configs.

## Larger corpora

If you need hundreds of realistic pages rather than a handful of pinned
templates, these public Hugging Face datasets are useful. They are not vendored
here because of size, image-only formats, or form-level rights:

- [`ibm-research/VAREX`](https://huggingface.co/datasets/ibm-research/VAREX)
  (CDLA-Permissive-2.0): 1,777 filled government forms with synthetic values.
  Values live in AcroForm widgets, so flatten (`pymupdf.Document.bake()`) before
  text/PII scanning.
- [`jbarrow/CommonForms`](https://huggingface.co/datasets/jbarrow/CommonForms)
  (Apache-2.0 annotations): roughly 450,000 page images with text/checkbox/
  signature boxes. The underlying crawled forms have mixed rights, so do not
  redistribute samples blindly.
- [`Symage/synthetic-us-forms-preview`](https://huggingface.co/datasets/Symage/synthetic-us-forms-preview)
  (CC-BY-4.0): 525 synthetic 300 dpi form page images with FUNSD/LayoutLM
  annotations. Images only, not fillable templates.

The vendored IRS/USCIS templates are preferable for deterministic masking
tests because we control the values, page types, and coordinates.
