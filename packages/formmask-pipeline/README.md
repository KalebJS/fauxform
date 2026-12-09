# formmask-pipeline

Batch orchestration shared by the CLI and the FastAPI workbench:

- `resolve_inputs` resolves a directory or glob to PDF paths
- `run_batch` runs `DocumentPipeline` per input, reporting progress and cancellation
- `generate_review` writes the self-contained `review.html`
- `registry` runs one stage at a time and writes `<stage>_report.json`
- `document` implements page observation/OCR, whole-document recognition,
  per-page registration, masking, all-page verification and manifest v2
- `routing` maps page types to reference pages and applicable fields
- `pii` maps target boxes to reference boxes and writes accepted candidates
  into config YAML
- `eval` aggregates stage reports and run manifests for efficacy review
  (labeled page/field scoring is deferred until real fixtures exist)

The batch writes one `<name>.masked.pdf` per input plus `manifest.jsonl` with a
`pages` array and flattened compatibility fields. See `docs/architecture.md`
for the stage table and roadmap.
