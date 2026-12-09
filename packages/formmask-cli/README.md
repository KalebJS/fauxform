# formmask-cli

The `formmask` command:

```
formmask init    --pdf SAMPLE.pdf [--page 1] [--dpi 150] --out form.yaml
formmask anchors --config form.yaml [--auto]
formmask doctor  --config form.yaml --input FILE [--page N]
formmask run     --config form.yaml --input DIR_OR_GLOB --out OUTDIR \
                 [--seed 1] [--limit N] [--dry-run] [--review]
formmask stage   STAGE --input FILE [--config form.yaml] [--page N] [--out DIR]
formmask stage   verify --input FILE --out RUN_OUT [--page N] [--output PDF]
formmask pii     --config form.yaml --input FILE [--page N] \
                 [--detector regex|presidio] [--accept N[,N]|all] [--json]
formmask eval    REPORT_OR_DIR_OR_MANIFEST... [--out FILE] [--require-ok]
formmask review  --out OUTDIR
formmask serve   --config form.yaml [--port 8765]
```

`stage` names come from `formmask_pipeline.STAGES`; each run returns a JSON
`StageResult` and can write `<stage>_report.json` for inspection. `mask` writes
`<stem>.page<N>.masked.pdf`; `verify` reads a completed run's
`manifest.jsonl`. `pii` prints reviewable candidates; `--accept` writes the
selected candidates into the config as `source: auto_pii` fields.

Run from a checkout with `python -m formmask_cli` or the installed `formmask`
console script.
