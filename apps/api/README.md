# formmask-api

FastAPI backend for the local workbench and batch runs.

```bash
formmask-api --config examples/form4471c.yaml --port 8765
# or
python -m formmask_api --config examples/form4471c.yaml
```

The API binds a loopback address only; `--host` rejects anything else because
the routes expose unauthenticated local-path reads and writes. `app.py` contains
the routes, `ui.py` holds the inline workbench fallback, and `jobs.py` holds
background job state. The alpha React SPA in `apps/web` consumes the same
`/api/*` routes; CORS is preconfigured for Vite on port 5173.

## Path and trust model

This is a single-user local tool, not a multi-tenant service. Any client that
can reach the loopback port can read or write any path the API process can
access: `GET`/`POST /api/config?path=`, `GET /api/pdfinfo?pdf=`,
`GET /api/page`/`/api/crop?pdf=`, the `config`/`out` fields on `/api/pii` and
`/api/stage/{stage}`, `/api/pii/accept`, `/api/pii/queue?out=`, and the
`config`/`inputs`/`out` fields on `/api/run`. There is no authentication and no
filesystem allowlist.

Do not bind the API to a non-loopback interface or put it behind a proxy that
exposes it to other users. If stronger isolation is needed, run it as a
dedicated unprivileged user or container with only the document directories
mounted, and add a deployment-level root check.

Alpha additions:

- `GET /api/pdfinfo?pdf=` — page count, page sizes, rotation and labels.
- `GET /api/config?path=` — read a specific config without changing the active
  config; the response includes `valid` and `validation_error`.
- `POST /api/config?path=` — validate and save a config; a successful save makes
  it the active config.
- `POST /api/run` — `{config?, inputs, seed, out?}` runs a batch. Each job writes
  to `<out>/<job_id>/` and appends prefixed records to `<out>/manifest.jsonl`,
  so earlier runs and their masked PDFs are preserved.

PII routes:

- `POST /api/pii` — `{config?, pdf, page, detector?, page_type?, language?,
  model?, min_confidence?}` runs the `pii` stage and returns candidates with
  `box_source`, `box_target` and `box_ref`. Omitted detector/language/model/
  threshold fall back to the config `pii` block.
- `POST /api/pii/accept` — `{config?, candidates: [...]}` appends explicitly
  selected candidates to the named config and returns the new fields. It does
  not change the active config.
- `GET /api/pii/queue?out=DIR` — reads `pii_queue.jsonl` from `DIR` and returns
  the queued candidates. For API jobs, pass the job directory (`<out>/<job_id>`),
  which is where a run with `pii.scan_on_run: true` writes the queue.

The workbench PII tab uses these routes, including loading a run's queue;
candidates are never auto-accepted.

Stage routes call the same `formmask_pipeline.registry` as the CLI:

- `GET /api/stages` — stage names, descriptions and which stages are optional.
- `POST /api/stage/{stage}` — `{pdf?, config?, out?, page?, page_type?,
  output?, detector?, seed?, debug?}` runs one stage and returns its
  `StageResult` envelope. `pdf` falls back to the config reference; `config`
  falls back to the active config; `debug` writes `<stage>_report.json` into
  `out`. Unknown stages return 404, bad inputs return 400.
