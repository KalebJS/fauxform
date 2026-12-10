# formmask-cli

The `formmask` command:

```
formmask init    --pdf SAMPLE.pdf [--page 1] [--page-type NAME=PAGE ...] [--dpi 150] --out form.yaml
formmask anchors --config form.yaml [--auto]
formmask doctor  --config form.yaml --input FILE [--page N] [--page-map P=TYPE]
formmask run     --config form.yaml --input DIR_OR_GLOB --out OUTDIR \
                 [--seed 1] [--limit N] [--dry-run] [--review] \
                 [--page-map P=TYPE,...] [--allow-unrecognized] \
                 [--require-registration] [--require-page-types]
formmask stage   STAGE --input FILE [--config form.yaml] [--page N] \
                 [--page-type TYPE] [--page-map P=TYPE,...] [--out DIR] \
                 [--output PDF] [--detector regex|forms|presidio] [--language LANG] \
                 [--model MODEL] [--min-confidence N] \
                 [--scan-source reference|target] [--seed N]
formmask stage   verify --input FILE --out RUN_OUT [--page N] [--output PDF]
formmask pii     --config form.yaml (--input FILE | --queue FILE) [--page N] \
                 [--page-type TYPE] [--page-map P=TYPE,...] \
                 [--detector regex|forms|presidio] [--language LANG] [--model MODEL] \
                 [--min-confidence N] [--scan-source reference|target] \
                 [--accept N[,N]|all] [--json] [--seed N]
formmask eval    REPORT_OR_DIR_OR_MANIFEST... [--out FILE] [--require-ok]
formmask review  --out OUTDIR
formmask serve   --config form.yaml [--port 8765]
```

`stage` names come from `formmask_pipeline.STAGES`; each run returns a JSON
`StageResult` and can write `<stage>_report.json` for inspection. `mask` writes
`<stem>.page<N>.masked.pdf`; `verify` reads a completed run's
`manifest.jsonl`. `pii` prints reviewable candidates, or reads a run's queue
with `--queue`; `--accept` writes the selected candidates into the config as
`source: auto_pii` fields pinned to the detected page. Pass
`--scan-source reference` when `--input` is the config's reference PDF (or the
same image in the reference frame); otherwise the default `target` frame can
pin accepted fields to the detected target page.

`run` fails verification when a page cannot be recognized while the config has
configured fields; pass `--allow-unrecognized` to accept those pages. Pass
`--require-registration` to also fail pages whose ORB registration fell back to
identity (the warning remains non-fatal by default). Pass
`--require-page-types` to fail when a configured page type is absent; by
default those unpinned fields are left unmasked with a warning.

Run from a checkout with `python -m formmask_cli` or the installed `formmask`
console script.
