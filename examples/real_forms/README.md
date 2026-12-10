# Realistic form examples

These configs exercise dense, real-world layouts using filled IRS/USCIS
forms. The blank templates are pinned public-domain documents under
`samples/templates/`; the filled PDFs are generated from fictional data and are
gitignored.

## Generate the fixtures

From the repo root:

```bash
.venv/bin/python samples/make_samples.py
# or regenerate only the realistic fixtures:
.venv/bin/python samples/real_forms.py
```

Each form is generated twice from the same blank template: a primary filled
PDF and an `_alt.pdf` variant with a different identity, address, SSN, and
dates. The same config covers both; boxes in the YAML are the union of the two
value boxes, so tests exercise "same layout, different values".

`--write-configs` rewrites the YAML files in this directory from the form specs.
Do not hand-edit the generated boxes; change `samples/real_forms.py` and rerun:

```bash
.venv/bin/python samples/real_forms.py --write-configs
```

## Run

```bash
.venv/bin/formmask run --config examples/real_forms/w9.yaml \
  --input samples/generated/w9_filled.pdf --out /tmp/fm_w9 --seed 7 --review
.venv/bin/formmask run --config examples/real_forms/w9.yaml \
  --input samples/generated/w9_filled_alt.pdf --out /tmp/fm_w9_alt --seed 7 --review

.venv/bin/formmask run --config examples/real_forms/w4.yaml \
  --input samples/generated/w4_filled.pdf --out /tmp/fm_w4 --seed 7 --review

.venv/bin/formmask run --config examples/real_forms/i9.yaml \
  --input samples/generated/i9_filled.pdf --out /tmp/fm_i9 --seed 7 --review

.venv/bin/formmask run --config examples/real_forms/w9_scan.yaml \
  --input samples/generated/w9_scan.pdf --out /tmp/fm_w9_scan --seed 7 --review

.venv/bin/formmask run --config examples/real_forms/i9_scan.yaml \
  --input samples/generated/i9_scan.pdf --out /tmp/fm_i9_scan --seed 7 --review
```

Use `--require-page-types` to make missing page types a hard failure, matching
the automated tests.

## What each example covers

| Config | Pages | Coverage |
| --- | --- | --- |
| `w9.yaml` | 6 | Pure text layer, dense instructions pages, split-field SSN/EIN, checkbox masking, repeated instruction page type, two value sets |
| `w4.yaml` | 5 | Text form, five page types, checkbox, numeric worksheet fields on a later page, two value sets |
| `i9.yaml` | 4 | Hybrid text/image pages, 33 fields across three page types, comb SSN, signatures, repeated sections, dense government layout, two value sets |
| `w9_scan.yaml` | 1 | Image-only W-9 page under six transform conditions; registration + deskew + raster masking |
| `i9_scan.yaml` | 1 | Image-only I-9 employee page with rotation, scale, shift and noise; dense raster masking |

## W-9 transform set

All six scans are generated from the same filled W-9 page and run against
`w9_scan.yaml`. Tests assert that deskew and registration recover the known
transform, verification passes, and every text field uses the raster path.

| Fixture | Transform |
| --- | --- |
| `w9_scan.pdf` | 1.5° rotation, 0.995 scale, shift, noise σ=3 |
| `w9_scale_down.pdf` | 0.97 scale |
| `w9_scale_up.pdf` | 1.03 scale |
| `w9_rotate.pdf` | 2.5° rotation |
| `w9_noise.pdf` | Gaussian noise σ=12, no geometry change |
| `w9_combo.pdf` | −2.0° rotation, 1.02 scale, shift, noise σ=8 |

The I-9 scan uses 1.0° rotation, 0.99 scale, shift and noise σ=4.

The W-9 fixture also exercises raster fallback for split spans (SSN/EIN), while
the I-9 fixture exercises local inpainted patches on a page with a background
image. The scan fixtures have no text layer, so every field must be erased or
replaced through the raster path.

## Template provenance

See `samples/templates/README.md` for source URLs, hashes, licensing, refresh
instructions, and notes on larger Hugging Face corpora.
